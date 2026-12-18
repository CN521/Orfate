import os
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Request
from sqlalchemy import text

from app.admin.procurement_routes import access, verify_operator
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin.workspace import allowed
from app.core.errors import ApiError
from app.core.service import Actor
from app.inventory.ledger import movement
from app.shopify.mutations import SELLABLE_STATUSES, can_disable_discount
from app.shopify.outbox import advisory, enqueue, set_expected

router = APIRouter(prefix="/admin/v1/shopify")


class DriftAction(ConfirmedAction):
    resolution: Literal["restore", "accept"]


def controls(auth, user, *, write=False):
    return access(auth, user, "system", write=write)


def restore_intent(connection, row):
    target, field, expected = row["resource_gid"], row["field"], row["expected"]
    if field == "discount":
        if not can_disable_discount(expected, row["observed"]):
            raise ApiError(
                "operation_conflict", {"message": "该折扣的完整规则尚未接入写回。"}
            )
        return "discount_disable", {
            "target": target,
            "value": row["observed"]["__typename"],
        }
    if expected is None:
        raise ApiError("operation_conflict", {"message": "没有可写回的已确认值。"})
    payload = {"target": target, "value": expected}
    if field == "price":
        product = connection.scalar(
            text("""
            SELECT p.shopify_product_id FROM products p JOIN variants v ON v.product_id=p.id
            WHERE v.shopify_variant_id=:target AND v.deleted_at IS NULL AND p.deleted_at IS NULL
        """),
            {"target": target},
        )
        if not product:
            raise ApiError("not_found")
        return "variant_price", payload | {"product": product}
    if field == "status":
        return "product_status", payload
    if field.startswith("publication:"):
        return "publication", payload | {"publication": field.split(":", 1)[1]}
    if field.startswith("inventory:"):
        return "inventory_set", payload | {
            "location": field.split(":", 1)[1],
            "expected": row["observed"],
        }
    raise ApiError("operation_conflict")


def accept_observed(unit, row):
    field, target, value = row["field"], row["resource_gid"], row["observed"]
    if field == "discount":
        return
    variant = field == "price" or field.startswith("inventory:")
    table = unit.service.tables["variants" if variant else "products"]
    if field.startswith("inventory:"):
        if (
            not os.environ.get("ORFATE_SHOPIFY_LOCATION_ID")
            or field != "inventory:" + os.environ["ORFATE_SHOPIFY_LOCATION_ID"]
        ):
            raise ApiError(
                "operation_conflict",
                {"message": "该仓位不是已配置的 Orfate 库存仓位。"},
            )
        key, values = "inventory_item_id", {"available_quantity": value}
    elif field == "price":
        amount = Decimal(value) * 100
        if amount != amount.to_integral_value():
            raise ApiError("validation_failed")
        key, values = "shopify_variant_id", {"price_minor": int(amount)}
    else:
        key = "shopify_product_id"
        published = value in SELLABLE_STATUSES if field == "status" else value
        values = {"published": published}
    current = (
        unit.connection.execute(
            table.select()
            .where(table.c[key] == target, table.c.deleted_at.is_(None))
            .with_for_update()
        )
        .mappings()
        .first()
    )
    if not current:
        raise ApiError("not_found")
    if field.startswith("inventory:"):
        location = field.split(":", 1)[1]
        if unit.connection.scalar(
            text("""
            SELECT EXISTS (SELECT 1 FROM shopify_outbox WHERE status='pending'
                AND action IN ('inventory_adjust','inventory_set')
                AND payload->>'target'=:target AND payload->>'location'=:location)
        """),
            {"target": target, "location": location},
        ):
            raise ApiError(
                "operation_conflict", {"message": "该规格仍有库存操作待同步。"}
            )
        previous = current["available_quantity"]
        if previous is not None:
            movement(
                unit,
                value - previous,
                "shopify_accept",
                row["id"],
                variant_id=current["id"],
                location=location,
                shopify_sync_status="written",
            )
    if (
        not variant
        and values["published"]
        and not (current["attributeless"] or current["composition_id"])
    ):
        raise ApiError("operation_conflict", {"message": "作品还未满足上架条件。"})
    unit.change(table, current["id"], current["version"], values)


@router.get("/status")
def status(auth: Auth, user: Staff):
    grants = controls(auth, user)
    with auth.connect() as connection:
        batches = connection.execute("""
            SELECT batch_key,target_count,created_at FROM shopify_write_batches
            WHERE status='held' ORDER BY created_at DESC LIMIT 50
        """).fetchall()
        drifts = connection.execute("""
            SELECT id,resource_gid,field,expected,observed,opened_at FROM shopify_drift
            WHERE status='open' ORDER BY opened_at DESC LIMIT 100
        """).fetchall()
        runs = connection.execute("""
            SELECT run_key,started_at,finished_at,record_count,failure FROM shopify_sync_runs
            ORDER BY started_at DESC LIMIT 10
        """).fetchall()
    return {
        "batches": batches,
        "drifts": [
            row
            | {
                "can_restore": (
                    can_disable_discount(row["expected"], row["observed"])
                    if row["field"] == "discount"
                    else row["expected"] is not None
                    and not row["field"].startswith("checkout_inventory:")
                )
            }
            for row in drifts
        ],
        "runs": runs,
        "can_write": allowed(user, grants, "system", write=True),
    }


@router.post("/batches/{batch_key}/confirm", dependencies=WRITE)
def confirm_batch(
    batch_key: str, body: ConfirmedAction, request: Request, auth: Auth, user: Staff
):
    controls(auth, user, write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "shopify.confirm_batch", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "system")
        confirmed = unit.connection.scalar(
            text("""
            UPDATE shopify_write_batches SET status='ready',confirmed_by=:by,confirmed_at=now()
            WHERE batch_key=:key AND status='held' RETURNING target_count
        """),
            {"key": batch_key, "by": user["id"]},
        )
        if confirmed is None:
            raise ApiError("operation_conflict")
        unit.trace_documents.append(("batch", batch_key))
        unit.external_impacts.append(
            {
                "kind": "shopify_batch_confirmed",
                "batch_key": batch_key,
                "products": confirmed,
            }
        )
    return {"confirmed": True}


@router.post("/drift/{drift_id}/resolve", dependencies=WRITE)
def resolve_drift(
    drift_id: int, body: DriftAction, request: Request, auth: Auth, user: Staff
):
    return resolve_shopify_drift(drift_id, body, request, auth, user)


def resolve_shopify_drift(drift_id, body, request, auth, user, *, product_id=None):
    module = "system" if product_id is None else "products"
    access(auth, user, module, write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "shopify.resolve_drift", reason=body.reason
    ) as unit:
        verify_operator(unit, user, module)
        resource = unit.connection.scalar(
            text("SELECT resource_gid FROM shopify_drift WHERE id=:id"),
            {"id": drift_id},
        )
        if not resource:
            raise ApiError("not_found")
        if product_id is not None and not unit.connection.scalar(
            text("""
                SELECT EXISTS (
                  SELECT 1 FROM products p LEFT JOIN variants v ON v.product_id=p.id AND v.deleted_at IS NULL
                  WHERE p.id=:id AND p.deleted_at IS NULL
                    AND :resource IN (p.shopify_product_id,v.shopify_variant_id,v.inventory_item_id)
                )
            """),
            {"id": product_id, "resource": resource},
        ):
            raise ApiError("not_found")
        advisory(unit.connection, f"shopify-sync:{resource}")
        row = (
            unit.connection.execute(
                text("""
            SELECT * FROM shopify_drift WHERE id=:id AND status='open' FOR UPDATE
        """),
                {"id": drift_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise ApiError("not_found")
        if row["field"].startswith("checkout_inventory:"):
            raise ApiError(
                "operation_conflict",
                {"message": "交易库存对账记录只供核对。库存调整请使用库存模块。"},
            )
        if body.resolution == "restore":
            action = restore_intent(unit.connection, row)
            enqueue(unit.connection, f"drift-{drift_id}", [action])
        else:
            accept_observed(unit, row)
            set_expected(
                unit.connection, row["resource_gid"], row["field"], row["observed"]
            )
        unit.connection.execute(
            text("""
            UPDATE shopify_drift SET status=:status,resolved_by=:by,resolved_at=now(),resolution_reason=:reason WHERE id=:id
        """),
            {
                "status": "restore_queued"
                if body.resolution == "restore"
                else "accepted",
                "by": user["id"],
                "id": drift_id,
                "reason": body.reason,
            },
        )
        unit._write_history(
            "shopify_drift", drift_id, "resolution", row["observed"], body.resolution
        )
        unit.external_impacts.append(
            {"kind": "shopify_drift_resolution", "drift_id": drift_id}
        )
    return {"resolved": True}
