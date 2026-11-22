import json
from decimal import Decimal

from sqlalchemy import text

from app.inventory.ledger import movement
from app.shopify.client import ShopifyError
from app.shopify.mutations import PRODUCT_STATUSES, REVERSIBLE_VALUES, money

CATALOG_TYPES = {
    "catalog.price",
    "catalog.publication",
    "approval.execute",
    "approval.confirm",
    "approval.expedite",
}
INVENTORY_TYPES = {
    "inventory.production",
    "inventory.finished_adjust",
    "procurement.receive",
}
SOURCE_KINDS = {"shopify_catalog_write", "shopify_inventory"}
REVERSE_QUERY = {
    "variant_price": (
        "variant",
        """query UndoPrice($id:ID!) {
        variant: productVariant(id:$id) { value: price }
    }""",
    ),
    "product_status": (
        "product",
        """query UndoStatus($id:ID!) {
        product(id:$id) { value: status }
    }""",
    ),
    "publication": (
        "product",
        """query UndoPublication($id:ID!,$publication:ID!) {
        product(id:$id) { value: publishedOnPublication(publicationId:$publication) }
    }""",
    ),
}


class ReversalConflict(ValueError):
    pass


def source_impacts(operation):
    return [
        impact
        for impact in operation["external_impacts"] or []
        if impact.get("kind") in SOURCE_KINDS
    ]


def linked_scope(operation):
    kinds = {impact["kind"] for impact in source_impacts(operation)}
    if operation["type"] in CATALOG_TYPES and kinds == {"shopify_catalog_write"}:
        return "products"
    if operation["type"] in INVENTORY_TYPES and kinds == {"shopify_inventory"}:
        return (
            "procurement" if operation["type"] == "procurement.receive" else "inventory"
        )
    return None


def retained_record(operation, table):
    return (linked_scope(operation) == "products" and table == "approvals") or (
        linked_scope(operation) == "procurement" and table == "purchase_receipts"
    )


def read_value(client, action, payload):
    field, query = REVERSE_QUERY[action]
    variables = {"id": payload["target"]}
    if action == "publication":
        variables["publication"] = payload["publication"]
    record = client.execute(query, variables, attempts=1).get(field)
    if not isinstance(record, dict) or record.get("value") is None:
        raise ShopifyError("shopify_reversal_target_missing")
    value = record["value"]
    if (action == "product_status" and value not in PRODUCT_STATUSES) or (
        action == "publication" and type(value) is not bool
    ):
        raise ShopifyError("shopify_reversal_response")
    try:
        return normalized(action, value)
    except ValueError as error:
        raise ShopifyError("shopify_reversal_response") from error


def normalized(action, value):
    return money(value) if action == "variant_price" else value


def field_for(action, payload):
    if action == "variant_price":
        return "price"
    if action == "product_status":
        return "status"
    return "publication:" + payload["publication"]


def undo_local_value(connection, action, payload):
    if action == "variant_price":
        return connection.scalar(
            text("""
            SELECT v.price_minor FROM variants v JOIN products p ON p.id=v.product_id
            WHERE v.shopify_variant_id=:target AND p.shopify_product_id=:product
              AND v.deleted_at IS NULL AND p.deleted_at IS NULL FOR SHARE OF v
        """),
            payload,
        )
    return connection.scalar(
        text("""
        SELECT published FROM products WHERE shopify_product_id=:target
          AND deleted_at IS NULL FOR SHARE
    """),
        payload,
    )


def protect_local_values(connection, steps):
    for action, payload in steps:
        if action in REVERSIBLE_VALUES:
            value = undo_local_value(connection, action, payload)
            if value is None:
                raise ReversalConflict("Shopify 商品关联已变更，请核对后重试。")
            payload["undo_local"] = value


def prior_value(connection, row, snapshot):
    before = row["before_value"]
    if before is not None:
        return before
    action, payload = row["action"], row["payload"]
    previous = connection.scalar(
        text("""
        SELECT written_value FROM shopify_outbox
        WHERE (written_at,id)<(:written_at,:id) AND status='written'
          AND action=:action AND payload->>'target'=:target
          AND payload->>'publication' IS NOT DISTINCT FROM :publication
        ORDER BY written_at DESC,id DESC LIMIT 1
    """),
        {
            "id": row["id"],
            "written_at": row["written_at"],
            "action": action,
            "target": payload["target"],
            "publication": payload.get("publication"),
        },
    )
    if previous is not None and action != "variant_price":
        return previous
    if action == "variant_price":
        variant = connection.scalar(
            text("SELECT id FROM variants WHERE shopify_variant_id=:target"),
            {"target": payload["target"]},
        )
        original = snapshot.get(("variants", variant), {}).get("price_minor")
        if original is not None:
            return money(Decimal(original) / 100)
    raise ReversalConflict("这笔历史 Shopify 写入缺少原值，请从 Shopify 核对后处理。")


def plan_reversal(connection, operations, read_snapshot):
    actions = []
    for operation in operations:
        if not linked_scope(operation):
            continue
        snapshot = read_snapshot(operation)
        pieces = [
            row["id"]
            for row in snapshot
            if row["table"] == "pieces" and row["before"] is None
        ]
        if pieces and connection.scalar(
            text("""
            SELECT EXISTS (SELECT 1 FROM piece_photos WHERE piece_id=ANY(:pieces) AND deleted_at IS NULL)
        """),
            {"pieces": pieces},
        ):
            raise ReversalConflict(
                "已为该批次的作品提交实拍图。请先核对作品，再通过库存调整处理。"
            )
        originals = {(row["table"], row["id"]): row["before"] or {} for row in snapshot}
        for impact in source_impacts(operation):
            rows = (
                connection.execute(
                    text("""
                SELECT id,action,payload,status,written_at,written_value,before_value
                FROM shopify_outbox WHERE batch_key=:key ORDER BY position
            """),
                    {"key": impact["batch_key"]},
                )
                .mappings()
                .all()
            )
            if not rows or any(
                row["status"] != "written" or row["written_at"] is None for row in rows
            ):
                raise ReversalConflict(
                    "这笔 Shopify 写入尚未全部成功。请先核对同步结果。"
                )
            for row in rows:
                payload, action = dict(row["payload"]), row["action"]
                if action == "inventory_adjust":
                    if connection.scalar(
                        text("""
                        SELECT EXISTS (SELECT 1 FROM shopify_outbox WHERE status='pending'
                            AND action='inventory_set' AND payload->>'target'=:target
                            AND payload->>'location'=:location)
                    """),
                        payload,
                    ):
                        raise ReversalConflict(
                            "该规格有盘点待同步，请核对结果后再撤销。"
                        )
                    reverse = payload | {"value": -payload["value"]}
                elif action in REVERSIBLE_VALUES:
                    reverse = {
                        key: value
                        for key, value in payload.items()
                        if key != "catalog_cost_confirmation"
                    }
                    reverse["value"] = normalized(
                        action, prior_value(connection, row, originals)
                    )
                    reverse["undo_expected"] = normalized(action, row["written_value"])
                else:
                    raise ReversalConflict("该 Shopify 操作无法自动撤销。")
                actions.append(((row["written_at"], row["id"]), action, reverse))
    steps = []
    latest = {}
    for _, action, payload in sorted(actions, key=lambda row: row[0], reverse=True):
        if action in REVERSIBLE_VALUES:
            key = (action, payload["target"], payload.get("publication"))
            later = latest.get(key)
            if later is None:
                drift = connection.scalar(
                    text("""
                    SELECT EXISTS (SELECT 1 FROM shopify_drift
                        WHERE resource_gid=:target AND field=:field AND status='open'
                          AND observed IS DISTINCT FROM CAST(:expected AS jsonb))
                """),
                    {
                        "target": payload["target"],
                        "field": field_for(action, payload),
                        "expected": json.dumps(payload["undo_expected"]),
                    },
                )
                if drift:
                    raise ReversalConflict(
                        "Shopify 已出现新的越界改动，请先核对该字段。"
                    )
            elif later["value"] != payload["undo_expected"]:
                raise ReversalConflict("Shopify 写入之间有其他改动，无法整批撤销。")
            latest[key] = payload
        steps.append((action, payload))
    return steps


def reverse_movements(unit, operations, undo_batch):
    for operation in operations:
        if linked_scope(operation) not in {"inventory", "procurement"}:
            continue
        for impact in source_impacts(operation):
            rows = unit.connection.execute(
                text("""
                SELECT variant_id,material_batch_id,location,quantity_delta,reference_id,reference_type
                FROM admin_inventory_movements
                WHERE shopify_batch_key=:key
                  OR (reference_type='production' AND material_batch_id IS NOT NULL AND reference_id IN (
                    SELECT reference_id FROM admin_inventory_movements WHERE shopify_batch_key=:key AND reference_type='production'
                  ))
                ORDER BY id
            """),
                {"key": impact["batch_key"]},
            ).mappings()
            for row in rows:
                movement(
                    unit,
                    -row["quantity_delta"],
                    "undo",
                    operation["id"],
                    variant_id=row["variant_id"],
                    material_batch_id=row["material_batch_id"],
                    location=row["location"],
                    shopify_batch_key=undo_batch if row["variant_id"] else None,
                    shopify_sync_status="queued" if row["variant_id"] else None,
                )
