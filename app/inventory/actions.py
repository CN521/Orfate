import hashlib
import json

from sqlalchemy import text

from app.core.errors import ApiError
from app.inventory.ledger import movement
from app.inventory.stock import (
    MAX_AVAILABLE,
    available_after,
    change_material_batch,
    locked_variant,
    material_stocks,
    queue_delta,
    require_stock,
    shopify_stock,
)
from app.shopify.outbox import advisory, enqueue


def command(unit, action, body, execute, *, variant_id=None):
    request_key = str(body.request_key)
    raw = body.model_dump(mode="json", exclude={"reauthentication", "request_key"})
    fingerprint = hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()
    advisory(unit.connection, f"inventory-request:{request_key}")
    existing = (
        unit.connection.execute(
            text("""
        SELECT kind,recorded_by,fingerprint,result FROM inventory_actions WHERE request_key=:key
    """),
            {"key": request_key},
        )
        .mappings()
        .first()
    )
    if existing:
        if (existing["kind"], existing["recorded_by"], existing["fingerprint"]) != (
            action,
            unit.actor.record_id,
            fingerprint,
        ):
            raise ApiError("idempotency_conflict")
        return existing["result"]
    action_id = unit.connection.scalar(
        text("""
        INSERT INTO inventory_actions (request_key,fingerprint,kind,recorded_by,reason,variant_id)
        VALUES (:key,:fingerprint,:kind,:actor,:reason,:variant) RETURNING id
    """),
        {
            "key": request_key,
            "fingerprint": fingerprint,
            "kind": action,
            "actor": unit.actor.record_id,
            "reason": unit.reason,
            "variant": variant_id,
        },
    )
    unit.trace_objects.append(("inventory_actions", action_id, None, None))
    unit.trace_documents.append(("request", request_key))
    result, batch = execute(action_id)
    result["action_id"] = action_id
    unit.connection.execute(
        text("""
        UPDATE inventory_actions SET result=CAST(:result AS jsonb),shopify_batch_key=:batch WHERE id=:id
    """),
        {"result": json.dumps(result), "batch": batch, "id": action_id},
    )
    return result


def adjust_material(
    unit, action_id, batch_id, location, amount, *, target=None, sample_loss=False
):
    material_id = unit.connection.scalar(
        text("""
        SELECT material_id FROM material_batches WHERE id=:id AND deleted_at IS NULL
    """),
        {"id": batch_id},
    )
    if material_id is None:
        raise ApiError("not_found")
    material = material_stocks(unit.connection, {material_id})[material_id]
    if amount < 0:
        require_stock(material, location, -amount)
    reference = (
        "material_transfer"
        if target
        else "sample_loss"
        if sample_loss
        else "material_adjust"
    )
    change_material_batch(
        unit, material, batch_id, location, amount, reference, action_id
    )
    if target:
        change_material_batch(
            unit, material, batch_id, target, -amount, reference, action_id
        )
    return {
        "material_id": material_id,
        "batch_id": batch_id,
        "classification": reference,
    }


def adjust_finished(unit, action_id, batch_id, quantity, batch_key, variant_id):
    variant = locked_variant(unit, variant_id)
    table = unit.service.tables["product_batches"]
    batch = unit.record(table, batch_id, lock=True)
    if (
        not batch
        or batch["deleted_at"] is not None
        or batch["variant_id"] != variant_id
    ):
        raise ApiError("not_found")
    after = batch["quantity"] + quantity
    if not 0 <= after <= MAX_AVAILABLE:
        raise ApiError(
            "validation_failed", {"message": "调整后的成品批次数量超出允许范围。"}
        )
    item, location, remote = shopify_stock(unit.connection, variant)
    available = available_after(variant, remote["quantity"], quantity)
    unit.change(table, batch_id, batch["version"], {"quantity": after})
    unit.change(
        unit.service.tables["variants"],
        variant_id,
        variant["version"],
        {"available_quantity": available},
    )
    queue_delta(unit, item, location, quantity, batch_key)
    movement(
        unit,
        quantity,
        "finished_adjust",
        action_id,
        variant_id=variant_id,
        location=location,
        shopify_sync_status="queued",
        shopify_batch_key=batch_key,
    )
    return {
        "available": available,
        "batch_quantity": after,
        "batch_id": batch_id,
        "sync_status": "pending",
    }


def count_baseline(connection, variant):
    item, location, remote = shopify_stock(connection, variant, no_pending="all")
    conflict = connection.scalar(
        text("""
        SELECT max(o.finished_at) FROM inventory_actions a
        JOIN shopify_outbox o ON a.shopify_batch_key=o.batch_key
        WHERE a.variant_id=:id AND a.kind='count' AND o.failure='inventory_count_stale'
    """),
        {"id": variant["id"]},
    )
    if conflict and remote["fetched_at"] < conflict:
        raise ApiError(
            "operation_conflict",
            {"message": "上次盘点遇到 Shopify 库存变化。等待镜像刷新后请重新盘点。"},
        )
    return item, location, remote


def submit_count(unit, body, batch_key):
    variant = locked_variant(unit, body.variant_id)
    item, location, remote = count_baseline(unit.connection, variant)
    if remote["quantity"] != body.expected or remote["fetched_at"] != body.observed_at:
        raise ApiError(
            "operation_conflict", {"message": "Shopify 库存镜像已变更，请重新盘点。"}
        )
    enqueue(
        unit.connection,
        batch_key,
        [
            (
                "inventory_set",
                {
                    "target": item,
                    "location": location,
                    "expected": body.expected,
                    "value": body.quantity,
                },
            )
        ],
    )
    unit.external_impacts.append(
        {
            "kind": "shopify_inventory_count",
            "batch_key": batch_key,
            "expected": body.expected,
            "counted": body.quantity,
        }
    )
    return {
        "variant_id": body.variant_id,
        "expected": body.expected,
        "counted": body.quantity,
        "sync_status": "pending",
    }
