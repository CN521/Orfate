import hashlib
import json
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text

from app.catalog.price_guard import below_floor, cost_limits
from app.core.emergency import lock_emergency
from app.inventory.count_settlement import COUNT_KEY_PREFIX, count_request, finish_count
from app.shopify.client import MAX_ATTEMPTS, ShopifyError
from app.shopify.mutations import (
    REVERSIBLE_VALUES,
    SELLABLE_STATUSES,
    execute_mutation,
    identifier,
    money,
    mutation,
)
from app.shopify.reversal import normalized, read_value, undo_local_value

DEFAULT_FUSE = 20


def advisory(connection, name):
    connection.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:name,0))"), {"name": name}
    )


def alert(connection, kind, content):
    connection.execute(
        text("""
        INSERT INTO alerts(type,severity,content,status) VALUES (:kind,'important',:content,'open')
    """),
        {"kind": kind, "content": content},
    )


def enqueue(connection, batch_key, steps):
    """Submit already authorized business intents, atomically with their local changes."""
    identifier(batch_key)
    if not 1 <= len(steps) <= 2500:
        raise ValueError("Invalid Shopify write batch size")
    targets = set()
    for action, payload in steps:
        mutation(action, payload, "validation")
        if action in {"variant_price", "variant_sku"}:
            owner = connection.scalar(
                text("""
                SELECT p.shopify_product_id FROM variants v JOIN products p ON p.id=v.product_id
                WHERE v.shopify_variant_id=:variant AND v.deleted_at IS NULL AND p.deleted_at IS NULL
            """),
                {"variant": payload["target"]},
            )
            if owner != payload["product"]:
                raise ValueError("Variant is not associated with the specified product")
            targets.add(owner)
        elif action.startswith("inventory_"):
            owner = connection.scalar(
                text("""
                SELECT p.shopify_product_id FROM variants v JOIN products p ON p.id=v.product_id
                WHERE v.inventory_item_id=:item AND v.deleted_at IS NULL AND p.deleted_at IS NULL
            """),
                {"item": payload["target"]},
            )
            if not owner:
                raise ValueError(
                    "Inventory item is not associated with a local product"
                )
            targets.add(owner)
        elif action in {
            "product_code",
            "product_status",
            "publication",
            "product_upsert",
        }:
            targets.add(payload["target"])
    advisory(connection, f"shopify-batch:{batch_key}")
    fingerprint = hashlib.sha256(
        json.dumps(steps, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    existing = (
        connection.execute(
            text("""
        SELECT fingerprint,status FROM shopify_write_batches WHERE batch_key=:key
    """),
            {"key": batch_key},
        )
        .mappings()
        .first()
    )
    if existing:
        if existing["fingerprint"] != fingerprint:
            raise ValueError("Shopify write batch key is already in use")
        return existing["status"]
    threshold = connection.scalar(
        text("""
        SELECT value FROM settings WHERE setting_key='shopify.write_fuse' AND deleted_at IS NULL
    """)
    )
    threshold = threshold if type(threshold) is int and threshold >= 1 else DEFAULT_FUSE
    status = "held" if len(targets) > threshold else "ready"
    connection.execute(
        text("""
        INSERT INTO shopify_write_batches(batch_key,fingerprint,status,target_count)
        VALUES (:key,:fingerprint,:status,:count)
    """),
        {
            "key": batch_key,
            "fingerprint": fingerprint,
            "status": status,
            "count": len(targets),
        },
    )
    connection.execute(
        text("""
        INSERT INTO shopify_outbox(batch_key,position,action,payload)
        VALUES (:key,:position,:action,CAST(:payload AS jsonb))
    """),
        [
            {
                "key": batch_key,
                "position": i,
                "action": action,
                "payload": json.dumps(payload, allow_nan=False),
            }
            for i, (action, payload) in enumerate(steps)
        ],
    )
    if status == "held":
        alert(
            connection,
            "shopify_write_fuse",
            f"Shopify batch {batch_key} affecting {len(targets)} products requires confirmation.",
        )
    return status


def written_field(action, payload, value):
    if action == "variant_price":
        return "price", money(value)
    if action == "product_status":
        return "status", value
    if action == "publication":
        return "publication:" + payload["publication"], value
    if action.startswith("inventory_"):
        return "inventory:" + payload["location"], value
    if action == "discount_disable":
        return "discount", value
    return None


def set_expected(connection, resource, field, value, *, written=False):
    connection.execute(
        text("""
        INSERT INTO shopify_managed_values(resource_gid,field,expected,written_at)
        VALUES (:resource,:field,CAST(:value AS jsonb),CASE WHEN :written THEN now() ELSE NULL END)
        ON CONFLICT(resource_gid,field) DO UPDATE SET expected=excluded.expected,written_at=excluded.written_at
    """),
        {
            "resource": resource,
            "field": field,
            "value": json.dumps(value),
            "written": written,
        },
    )


def current_catalog_price(connection, payload):
    row = (
        connection.execute(
            text("""
        SELECT v.id,v.price_minor FROM variants v JOIN products p ON p.id=v.product_id
        WHERE v.shopify_variant_id=:target AND p.shopify_product_id=:product
          AND v.deleted_at IS NULL AND p.deleted_at IS NULL FOR SHARE OF v
    """),
            payload,
        )
        .mappings()
        .first()
    )
    price = Decimal(payload["value"]) * 100
    if not row or row["price_minor"] != price:
        return False
    costs, floor = cost_limits(connection, [row["id"]])
    highest, incomplete = costs.get(row["id"], (None, True))
    if below_floor(price, highest, floor) or (
        incomplete and not payload["catalog_cost_confirmation"]
    ):
        raise ShopifyError("shopify_price_cost_changed")
    return True


def record_inventory_quantity(connection, payload, quantity):
    connection.execute(
        text("""
        INSERT INTO shopify_mirror_inventory (shopify_id,payload,fetched_at)
        VALUES (:item,jsonb_build_object(CAST(:location AS text),CAST(:quantity AS int)),now())
        ON CONFLICT(shopify_id) DO UPDATE SET payload=shopify_mirror_inventory.payload || excluded.payload,
          fetched_at=excluded.fetched_at
    """),
        {
            "item": payload["target"],
            "location": payload["location"],
            "quantity": quantity,
        },
    )


def flush_one(engine, client, *, shop, count_service=None, on_count_stale=None):
    with engine.begin() as connection:
        lock_emergency(connection)
        if connection.scalar(
            text("SELECT value FROM settings WHERE setting_key='emergency_stop'")
        ):
            return False
        row = (
            connection.execute(
                text("""
            SELECT o.*,o.not_before<=now() AS due FROM shopify_outbox o JOIN shopify_write_batches b USING(batch_key)
            WHERE o.status='pending' AND b.status='ready'
            ORDER BY o.id LIMIT 1 FOR UPDATE OF o
        """)
            )
            .mappings()
            .first()
        )
        if not row or not row["due"]:
            return False
        payload, action = row["payload"], row["action"]
        advisory(connection, f"shopify-sync:{payload['target']}")
        stable_key = str(
            uuid5(
                NAMESPACE_URL,
                f"orfate-shopify:{shop}:{row['batch_key']}:{row['position']}",
            )
        )
        attempts = row["attempts"] + 1
        count = None
        try:
            tracked = action in REVERSIBLE_VALUES and row["batch_key"].startswith(
                "catalog-approval-"
            )
            if (
                "undo_expected" in payload
                and undo_local_value(connection, action, payload)
                != payload["undo_local"]
            ):
                raise ShopifyError("shopify_reversal_local_conflict")
            if action == "inventory_set" and row["batch_key"].startswith(
                COUNT_KEY_PREFIX
            ):
                count = count_request(connection, row, count_service)
            if (
                action == "variant_price"
                and "catalog_cost_confirmation" in payload
                and not current_catalog_price(connection, payload)
            ):
                connection.execute(
                    text("UPDATE shopify_outbox SET status='skipped' WHERE id=:id"),
                    {"id": row["id"]},
                )
                return True
            if (
                action == "product_status" and payload["value"] in SELLABLE_STATUSES
            ) or (action == "publication" and payload["value"]):
                allowed = connection.scalar(
                    text("""
                    SELECT attributeless OR composition_id IS NOT NULL FROM products
                    WHERE shopify_product_id=:target AND deleted_at IS NULL FOR SHARE
                """),
                    {"target": payload["target"]},
                )
                if not allowed:
                    raise ShopifyError("shopify_publication_gate")
            if tracked or "undo_expected" in payload:
                current = read_value(client, action, payload)
                desired = normalized(action, payload["value"])
                if tracked and row["before_value"] is None:
                    # Commit the original value before dispatch so retries cannot replace it.
                    connection.execute(
                        text("""
                        UPDATE shopify_outbox SET before_value=CAST(:value AS jsonb) WHERE id=:id
                    """),
                        {"value": json.dumps(current), "id": row["id"]},
                    )
                    return True
                expected = payload.get("undo_expected", row["before_value"])
                if current != expected and current != desired:
                    raise ShopifyError(
                        "shopify_reversal_conflict"
                        if "undo_expected" in payload
                        else "shopify_prewrite_conflict"
                    )
                value = (
                    desired
                    if current == desired
                    else execute_mutation(client, action, payload, stable_key)
                )
            elif count:
                # Prepare the local audit before sending the write, then commit it only on success.
                with connection.begin_nested():
                    finish_count(connection, row, count, count_service)
                    value = execute_mutation(client, action, payload, stable_key)
            elif action == "product_upsert":
                from app.shopify.product_sync import execute_product_upsert

                value = execute_product_upsert(connection, client, payload)
            else:
                value = execute_mutation(client, action, payload, stable_key)
        except ShopifyError as error:
            waiting_for_budget = error.code == "shopify_budget"
            if waiting_for_budget:
                attempts = row["attempts"]
            retry = error.retryable and attempts < MAX_ATTEMPTS
            connection.execute(
                text("""
                UPDATE shopify_outbox SET status=:status,attempts=:attempts,failure=:failure,
                    not_before=now()+make_interval(secs=>:wait),
                    finished_at=CASE WHEN :retry THEN NULL ELSE now() END WHERE id=:id
            """),
                {
                    "status": "pending" if retry else "failed",
                    "attempts": attempts,
                    "failure": error.code,
                    "retry": retry,
                    "wait": max(error.delay, 2 ** (attempts - 1)),
                    "id": row["id"],
                },
            )
            if not retry:
                connection.execute(
                    text("""
                    UPDATE shopify_outbox SET status='blocked' WHERE batch_key=:batch AND status='pending'
                """),
                    {"batch": row["batch_key"]},
                )
                alert(
                    connection,
                    "shopify_write_failure",
                    f"Shopify write {row['id']} stopped ({error.code}).",
                )
                if error.code == "inventory_count_stale" and on_count_stale:
                    try:
                        with connection.begin_nested():
                            on_count_stale(connection, payload["target"])
                    except (ShopifyError, KeyError, TypeError):
                        pass  # The next scheduled reconciliation will refresh the mirror.
            return not retry
        if action == "inventory_set" and value is None:
            value = payload["value"]
        if action in {"inventory_adjust", "inventory_set"} and value is not None:
            record_inventory_quantity(connection, payload, value)
        connection.execute(
            text("""
            UPDATE shopify_outbox SET status='written',attempts=:attempts,written_at=now(),finished_at=now(),
                failure=NULL,written_value=CAST(:value AS jsonb) WHERE id=:id
        """),
            {"attempts": attempts, "id": row["id"], "value": json.dumps(value)},
        )
        if field := written_field(action, payload, value):
            name, expected = field
            if expected is not None:
                set_expected(
                    connection, payload["target"], name, expected, written=True
                )
        return True
