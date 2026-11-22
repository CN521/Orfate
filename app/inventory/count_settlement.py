from uuid import uuid4

from sqlalchemy import text

from app.core.service import Actor, WriteUnit
from app.inventory.ledger import movement
from app.shopify.client import ShopifyError

COUNT_KEY_PREFIX = "inv-count-"


def count_request(connection, row, service):
    if service is None:
        raise ShopifyError("inventory_count_unconfigured", retryable=True)
    data = (
        connection.execute(
            text("""
        SELECT a.id,a.variant_id,a.recorded_by,a.reason,v.inventory_item_id,
               v.available_quantity,v.version
        FROM inventory_actions a JOIN variants v ON v.id=a.variant_id
        JOIN products p ON p.id=v.product_id
        LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
        WHERE a.shopify_batch_key=:key AND a.kind='count' AND v.deleted_at IS NULL
          AND p.deleted_at IS NULL AND COALESCE(m.payload->>'deleted','false')<>'true'
        FOR UPDATE OF v
    """),
            {"key": row["batch_key"]},
        )
        .mappings()
        .first()
    )
    if not data or data["inventory_item_id"] != row["payload"]["target"]:
        raise ShopifyError("inventory_count_target_changed")
    return data


def finish_count(connection, row, data, service):
    new_quantity = row["payload"]["value"]
    unit = WriteUnit(
        service,
        connection,
        Actor("staff", data["recorded_by"]),
        uuid4().hex,
        None,
        "inventory.count_applied",
        data["reason"],
    )
    before = data["available_quantity"]
    remote_delta = new_quantity - row["payload"]["expected"]
    local_delta = 0 if before is None else new_quantity - before
    variant_id = data["variant_id"]
    unit.change(
        service.tables["variants"],
        variant_id,
        data["version"],
        {"available_quantity": new_quantity},
    )
    movement(
        unit,
        remote_delta or local_delta,
        "inventory_count",
        data["id"],
        variant_id=variant_id,
        location=row["payload"]["location"],
        shopify_sync_status="written",
        shopify_batch_key=row["batch_key"],
    )
    unit.external_impacts.append(
        {
            "kind": "shopify_inventory_count_applied",
            "batch_key": row["batch_key"],
            "delta": remote_delta,
        }
    )
    unit.finish()
