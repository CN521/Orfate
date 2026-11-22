import os
from decimal import Decimal

from sqlalchemy import text

from app.core.errors import ApiError
from app.inventory.ledger import movement
from app.shopify.mutations import gid
from app.shopify.outbox import enqueue

MAX_AVAILABLE = 2**31 - 1
RESERVED = """
    SELECT material_id,sum(quantity) AS quantity FROM material_reservations
    WHERE deleted_at IS NULL AND status='reserved' AND (expires_at IS NULL OR expires_at>now())
    GROUP BY material_id
"""


def locked_variant(unit, variant_id):
    row = unit.record(unit.service.tables["variants"], variant_id, lock=True)
    if not row or row["deleted_at"] is not None:
        raise ApiError("not_found")
    if not unit.connection.scalar(
        text("""
        SELECT EXISTS (SELECT 1 FROM products p
            LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
            WHERE p.id=:id AND p.deleted_at IS NULL AND COALESCE(m.payload->>'deleted','false')<>'true')
    """),
        {"id": row["product_id"]},
    ):
        raise ApiError("not_found")
    return row


def stock_location():
    try:
        return gid(os.environ.get("ORFATE_SHOPIFY_LOCATION_ID"), "Location")
    except ValueError as error:
        raise ApiError(
            "service_paused", {"message": "尚未配置 Shopify 可售库存仓位。"}
        ) from error


def shopify_stock(connection, variant, *, no_pending="set"):
    item = variant["inventory_item_id"]
    if not item:
        raise ApiError("operation_conflict", {"message": "规格尚未关联 Shopify 库存。"})
    location = stock_location()
    pending = connection.scalar(
        text("""
        SELECT EXISTS (
            SELECT 1 FROM shopify_outbox
            WHERE payload->>'target'=:item AND payload->>'location'=:location AND status='pending'
              AND (action='inventory_set' OR (:all_writes AND action='inventory_adjust'))
        )
    """),
        {"item": item, "location": location, "all_writes": no_pending == "all"},
    )
    if pending:
        raise ApiError(
            "operation_conflict", {"message": "该规格有待同步库存操作，请稍后重试。"}
        )
    row = (
        connection.execute(
            text("""
        SELECT (payload->>:location)::integer AS quantity,fetched_at
        FROM shopify_mirror_inventory WHERE shopify_id=:item
    """),
            {"item": item, "location": location},
        )
        .mappings()
        .first()
    )
    if not row or row["quantity"] is None:
        raise ApiError(
            "operation_conflict",
            {"message": "该仓位尚无 Shopify 库存镜像，请等待同步。"},
        )
    return item, location, row


def available_after(variant, remote, delta):
    available = variant["available_quantity"]
    proposed = (remote if available is None else available) + delta
    if not 0 <= proposed <= MAX_AVAILABLE:
        raise ApiError(
            "validation_failed", {"message": "调整后的本地可售库存超出允许范围。"}
        )
    return proposed


def queue_delta(unit, item, location, delta, batch_key):
    enqueue(
        unit.connection,
        batch_key,
        [("inventory_adjust", {"target": item, "location": location, "value": delta})],
    )
    unit.external_impacts.append(
        {"kind": "shopify_inventory", "batch_key": batch_key, "delta": delta}
    )


def material_stocks(connection, material_ids, *, lock=True):
    rows = (
        connection.execute(
            text(
                """
        SELECT m.id,m.unit,m.warning_quantity,c.name,c.disabled,c.component_no
        FROM materials m JOIN components c ON c.id=m.component_id
        WHERE m.id=ANY(:ids) AND m.deleted_at IS NULL AND c.deleted_at IS NULL ORDER BY m.id
    """
                + (" FOR UPDATE OF m" if lock else "")
            ),
            {"ids": sorted(material_ids)},
        )
        .mappings()
        .all()
    )
    if len(rows) != len(material_ids):
        raise ApiError("not_found")
    stocks = (
        connection.execute(
            text(
                """
        SELECT s.*,b.material_id FROM material_stock s JOIN material_batches b ON b.id=s.batch_id
        WHERE b.material_id=ANY(:ids) AND b.deleted_at IS NULL AND s.deleted_at IS NULL
        ORDER BY b.received_on NULLS LAST,b.id,s.location
    """
                + (" FOR UPDATE OF s" if lock else "")
            ),
            {"ids": sorted(material_ids)},
        )
        .mappings()
        .all()
    )
    reserved = dict(
        connection.execute(
            text(
                "SELECT material_id,quantity FROM ("
                + RESERVED
                + ") r WHERE material_id=ANY(:ids)"
            ),
            {"ids": sorted(material_ids)},
        ).all()
    )
    return {
        row["id"]: dict(row)
        | {
            "stock": [stock for stock in stocks if stock["material_id"] == row["id"]],
            "reserved": reserved.get(row["id"], Decimal(0)),
        }
        for row in rows
    }


def material_free(material, location):
    quantity = sum(
        stock["quantity"]
        for stock in material["stock"]
        if stock["location"] == location
    )
    return quantity - material["reserved"] if location == "production" else quantity


def require_stock(material, location, amount):
    if amount > material_free(material, location):
        raise ApiError("out_of_stock", {"message": f"{material['name']}的可用量不足。"})


def change_material_batch(
    unit, material, batch_id, location, delta, reference_type, reference_id
):
    stock = next(
        (
            row
            for row in material["stock"]
            if row["batch_id"] == batch_id and row["location"] == location
        ),
        None,
    )
    quantity = (stock["quantity"] if stock else Decimal(0)) + delta
    if quantity < 0:
        raise ApiError("out_of_stock", {"message": "所选批次在此库位的库存不足。"})
    table = unit.service.tables["material_stock"]
    if stock:
        unit.change(table, stock["id"], stock["version"], {"quantity": quantity})
    else:
        # Existing rows can have been archived by older administrative workflows.
        previous = (
            unit.connection.execute(
                text("""
            SELECT id,version FROM material_stock WHERE batch_id=:batch AND location=:location
        """),
                {"batch": batch_id, "location": location},
            )
            .mappings()
            .first()
        )
        if previous:
            try:
                unit.restore(table, previous["id"], previous["version"])
            except ValueError as error:
                raise ApiError(
                    "operation_conflict",
                    {"message": "该批次的目标库位已归档，请先核对批次状态。"},
                ) from error
            unit.change(
                table, previous["id"], previous["version"] + 1, {"quantity": quantity}
            )
        else:
            unit.create(
                table,
                {"batch_id": batch_id, "location": location, "quantity": quantity},
            )
    values = {"material_batch_id": batch_id, "location": location}
    movement(unit, delta, reference_type, reference_id, **values)


def consume_material(unit, material, amount, batch_id):
    require_stock(material, "production", amount)
    for stock in material["stock"]:
        if stock["location"] == "production" and stock["quantity"] > 0:
            taken = min(amount, stock["quantity"])
            change_material_batch(
                unit,
                material,
                stock["batch_id"],
                "production",
                -taken,
                "production",
                batch_id,
            )
            amount -= taken
            if amount == 0:
                break
