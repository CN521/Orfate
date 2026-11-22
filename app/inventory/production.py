import hashlib
import json
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from sqlalchemy import text

from app.core.errors import ApiError
from app.inventory.ledger import movement
from app.inventory.stock import (
    available_after,
    consume_material,
    locked_variant,
    material_free,
    material_stocks,
    queue_delta,
    require_stock,
    shopify_stock,
)


def material_plan(connection, variant_id, quantity, *, lock=False):
    source = (
        connection.execute(
            text(
                """
        SELECT p.id AS product_id,p.product_code,p.composition_id,c.structure,v.id AS variant_id,
               v.version,v.sku
        FROM variants v JOIN products p ON p.id=v.product_id
        LEFT JOIN product_compositions c ON c.id=p.composition_id AND c.product_id=p.id
        LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
        WHERE v.id=:id AND p.deleted_at IS NULL AND v.deleted_at IS NULL
          AND COALESCE(m.payload->>'deleted','false')<>'true'
    """
                + (" FOR UPDATE OF p,v" if lock else "")
            ),
            {"id": variant_id},
        )
        .mappings()
        .first()
    )
    if not source:
        raise ApiError("not_found")
    parts = (source["structure"] or {}).get("parts", [])
    ids = {part["material"] for part in parts if type(part.get("material")) is int}
    known = {
        row["id"]: row
        for row in connection.execute(
            text("""
            SELECT m.id,c.component_no FROM materials m JOIN components c ON c.id=m.component_id
            WHERE m.id=ANY(:ids) AND m.deleted_at IS NULL AND c.deleted_at IS NULL AND NOT c.disabled
        """),
            {"ids": sorted(ids)},
        ).mappings()
    }
    missing, planned = [], {}
    for part in parts:
        material = known.get(part.get("material"))
        try:
            per_piece = Decimal(str(part.get("quantity")))
        except InvalidOperation:
            per_piece = Decimal(0)
        if (
            not material
            or material["component_no"] != part.get("component")
            or not per_piece.is_finite()
            or per_piece <= 0
        ):
            missing.append(part.get("slot", "未命名部件"))
            continue
        key = material["id"]
        planned[key] = planned.get(key, Decimal(0)) + per_piece * quantity
    if not parts:
        missing.append("该商品尚无用料清单")
    rows = [
        {"material_id": key, "quantity": str(planned[key].normalize())}
        for key in sorted(planned)
    ]
    stamp = [
        variant_id,
        source["version"],
        source["composition_id"],
        quantity,
        rows,
        missing,
    ]
    digest = hashlib.sha256(json.dumps(stamp, ensure_ascii=False).encode()).hexdigest()
    return dict(source) | {"items": rows, "missing": missing, "preview_digest": digest}


def reserve_piece_numbers(unit, batch, quantity):
    after = unit.connection.scalar(
        text("""
        UPDATE piece_number_counters SET next_number=next_number+:quantity
        WHERE scope='global' RETURNING next_number
    """),
        {"quantity": quantity},
    )
    table = unit.service.tables["pieces"]
    numbers = []
    for number in range(after - quantity, after):
        code = f"OF-{number:08d}"
        unit.create(
            table,
            {
                "piece_no": code,
                "product_id": batch["product_id"],
                "product_batch_id": batch["id"],
                "status": "allocated",
            },
        )
        numbers.append(code)
    return numbers


def production_preview(connection, variant_id, quantity):
    plan = material_plan(connection, variant_id, quantity)
    materials = material_stocks(
        connection, {row["material_id"] for row in plan["items"]}, lock=False
    )
    plan.pop("structure")
    for row in plan["items"]:
        material = materials[row["material_id"]]
        row.update(
            name=material["name"],
            unit=material["unit"],
            available=material_free(material, "production"),
        )
    return plan


def produce(
    unit,
    *,
    variant_id,
    quantity,
    preview_digest,
    actual,
    acknowledge_incomplete,
    cost,
    batch_key,
):
    plan = material_plan(unit.connection, variant_id, quantity, lock=True)
    variant = locked_variant(unit, variant_id)
    if plan["preview_digest"] != preview_digest:
        raise ApiError(
            "operation_conflict", {"message": "商品或构成已变更，请重新预览生产入库。"}
        )
    if plan["missing"] and not acknowledge_incomplete:
        raise ApiError(
            "validation_failed", {"message": "用料清单不完整，请核对并确认实际用料。"}
        )
    materials = material_stocks(unit.connection, set(actual))
    for key, amount in actual.items():
        if materials[key]["disabled"]:
            raise ApiError("validation_failed", {"message": "实际用料含已停用的配件。"})
        require_stock(materials[key], "production", amount)
    item, location, remote = shopify_stock(unit.connection, variant)
    available = available_after(variant, remote["quantity"], quantity)
    batch = unit.create(
        unit.service.tables["product_batches"],
        {
            "batch_no": "PB-" + uuid4().hex.upper(),
            "product_id": variant["product_id"],
            "variant_id": variant["id"],
            "quantity": quantity,
            "production_cost_minor": cost,
            "currency": variant["currency"] if cost is not None else None,
            "stocked_at": unit.now,
        },
    )
    for key in sorted(actual):
        consume_material(unit, materials[key], actual[key], batch["id"])
    pieces = reserve_piece_numbers(unit, batch, quantity)
    queue_delta(unit, item, location, quantity, batch_key)
    unit.change(
        unit.service.tables["variants"],
        variant_id,
        variant["version"],
        {"available_quantity": available},
    )
    movement(
        unit,
        quantity,
        "production",
        batch["id"],
        variant_id=variant_id,
        location=location,
        shopify_sync_status="queued",
        shopify_batch_key=batch_key,
    )
    return {
        "batch_id": batch["id"],
        "batch_no": batch["batch_no"],
        "pieces": pieces,
        "available": available,
        "sync_status": "pending",
    }
