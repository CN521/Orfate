import os
from decimal import Decimal

from sqlalchemy import text

from app.catalog.price_guard import below_floor, cost_limits
from app.core.errors import ApiError
from app.shopify.mutations import gid
from app.shopify.outbox import enqueue

PRICE = "price.update"
BULK_PRICE = "price.bulk_update"
PUBLICATION = "product.publish"
ACTIONS = {PRICE, BULK_PRICE, PUBLICATION}


def prepare_prices(connection, changes):
    ids = sorted(change["variant_id"] for change in changes)
    if len(set(ids)) != len(ids):
        raise ApiError("validation_failed", {"message": "同一规格只能提交一次。"})
    variants = {
        row["id"]: row
        for row in connection.execute(
            text("""
            SELECT v.id, v.version, v.sku, v.price_minor, v.currency, v.shopify_variant_id,
                   p.id AS product_id, p.shopify_product_id,
                   COALESCE((SELECT o.status FROM shopify_outbox o
                     WHERE o.action='variant_price' AND o.payload->>'target'=v.shopify_variant_id
                       AND starts_with(o.batch_key,'catalog-approval-')
                     ORDER BY o.id DESC LIMIT 1) IN ('failed','blocked'),FALSE) AS retry_sync
            FROM variants v JOIN products p ON p.id=v.product_id
            LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
            WHERE v.id=ANY(:ids) AND v.deleted_at IS NULL AND p.deleted_at IS NULL
              AND COALESCE(m.payload->>'deleted', 'false')<>'true'
            ORDER BY p.id,v.id FOR UPDATE OF p,v
        """),
            {"ids": ids},
        ).mappings()
    }
    if len(variants) != len(ids):
        raise ApiError("not_found")
    costs, floor = cost_limits(connection, ids)
    results = []
    for change in changes:
        row = variants[change["variant_id"]]
        if row["version"] != change["version"]:
            raise ApiError(
                "operation_conflict", {"message": "规格已变更，请重新预览。"}
            )
        if row["currency"] != "USD" or not (
            row["shopify_variant_id"] and row["shopify_product_id"]
        ):
            raise ApiError(
                "operation_conflict", {"message": "该规格尚未关联 USD 店铺商品。"}
            )
        price = change["price_minor"]
        changed = price != row["price_minor"] or row["retry_sync"]
        highest, incomplete = costs.get(row["id"], (None, True))
        margin = (
            (Decimal(price - highest) * 100 / price) if highest is not None else None
        )
        results.append(
            dict(row)
            | {
                "new_price_minor": price,
                "highest_cost_minor": highest,
                "gross_margin": margin,
                "needs_write": changed,
                "needs_confirmation": changed and incomplete,
                "blocked": changed and below_floor(price, highest, floor),
            }
        )
    return results, floor


def check_prices(rows, confirmed):
    if any(row["blocked"] for row in rows):
        raise ApiError(
            "validation_failed", {"message": "新价格低于在库最高成本所要求的毛利底线。"}
        )
    if {row["id"] for row in rows if row["needs_confirmation"]} - confirmed:
        raise ApiError("validation_failed", {"message": "在库成本不完整，请二次确认。"})


def load_product(connection, product_id):
    row = (
        connection.execute(
            text("""
        SELECT p.* FROM products p
        LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
        WHERE p.id=:id AND p.deleted_at IS NULL AND COALESCE(m.payload->>'deleted','false')<>'true'
        FOR UPDATE OF p
    """),
            {"id": product_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise ApiError("not_found")
    return row


def prepare_publication(connection, product_id, version, published):
    row = load_product(connection, product_id)
    if row["version"] != version:
        raise ApiError("operation_conflict", {"message": "商品已变更，请刷新。"})
    if published and not (row["attributeless"] or row["composition_id"]):
        raise ApiError("validation_failed", {"message": "请先录构成或标记无属性。"})
    if not row["shopify_product_id"]:
        raise ApiError("operation_conflict", {"message": "该商品尚未关联 Shopify。"})
    try:
        publication = gid(
            os.environ.get("ORFATE_SHOPIFY_PUBLICATION_ID"), "Publication"
        )
    except ValueError as error:
        raise ApiError(
            "service_paused", {"message": "尚未配置 Shopify 在线商店渠道。"}
        ) from error
    return row, publication


def apply_catalog_approval(unit, approval):
    connection = unit.connection
    allowed = connection.scalar(
        text("""
        SELECT s.level='super_admin' OR EXISTS (
            SELECT 1 FROM staff_permissions p WHERE p.staff_id=s.id
            AND p.permission_key='module.products:write' AND p.deleted_at IS NULL AND p.effective_at<=now()
        ) FROM staff s WHERE s.id=:id AND s.status='active' AND s.deleted_at IS NULL
    """),
        {"id": approval["applicant_id"]},
    )
    if not allowed:
        return False
    payload = approval["details"]["payload"]
    action = approval["operation_key"]
    unit.reason = approval["reason"]
    try:
        if action == PUBLICATION:
            row, channel = prepare_publication(
                connection,
                payload["product_id"],
                payload["version"],
                payload["published"],
            )
            published = payload["published"]
            target = row["shopify_product_id"]
            status = (
                "product_status",
                {"target": target, "value": "ACTIVE" if published else "DRAFT"},
            )
            publication = (
                "publication",
                {"target": target, "publication": channel, "value": published},
            )
            steps = [status, publication] if published else [publication, status]
            unit.change(
                unit.service.tables["products"],
                row["id"],
                row["version"],
                {"published": published},
            )
        else:
            rows, _ = prepare_prices(connection, payload["changes"])
            check_prices(rows, set(payload["confirmed_missing_cost_variants"]))
            steps = []
            for row in rows:
                if not row["needs_write"]:
                    continue
                unit.change(
                    unit.service.tables["variants"],
                    row["id"],
                    row["version"],
                    {"price_minor": row["new_price_minor"]},
                )
                steps.append(
                    (
                        "variant_price",
                        {
                            "target": row["shopify_variant_id"],
                            "product": row["shopify_product_id"],
                            "value": str(Decimal(row["new_price_minor"]) / 100),
                            "catalog_cost_confirmation": row["id"]
                            in payload["confirmed_missing_cost_variants"],
                        },
                    )
                )
    except ApiError:
        return "catalog_conditions_changed"
    if steps:
        key = f"catalog-approval-{approval['id']}"
        state = enqueue(connection, key, steps)
        unit.external_impacts.append(
            {"kind": "shopify_catalog_write", "batch_key": key, "status": state}
        )
