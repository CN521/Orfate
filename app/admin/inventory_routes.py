import os
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import text

from app.admin import workspace
from app.admin.procurement_routes import access, verify_operator
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin.runtime import database_engine
from app.core.errors import ApiError
from app.core.service import Actor
from app.inventory.actions import (
    adjust_finished,
    adjust_material,
    command,
    count_baseline,
    submit_count,
)
from app.inventory.count_settlement import COUNT_KEY_PREFIX
from app.inventory.production import produce, production_preview
from app.inventory.stock import MAX_AVAILABLE, RESERVED
from app.library.stock import STOCK_TOTALS

router = APIRouter(prefix="/admin/v1/inventory")

Location = Literal["production", "sample"]
Id = Annotated[int, Field(gt=0)]
Quantity = Annotated[Decimal, Field(gt=0, le=10**9, max_digits=16, decimal_places=6)]
Amount = Annotated[
    Decimal, Field(ge=-(10**9), le=10**9, max_digits=16, decimal_places=6)
]

VARIANTS = """
    SELECT v.id,v.version,v.sku,v.currency,v.available_quantity,
           p.product_code,m.payload->>'title' AS title,
           (stock.payload->>%s)::integer AS shopify_available,stock.fetched_at
    FROM variants v JOIN products p ON v.product_id=p.id
    LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
    LEFT JOIN shopify_mirror_inventory stock ON stock.shopify_id=v.inventory_item_id
    WHERE v.deleted_at IS NULL AND p.deleted_at IS NULL AND COALESCE(m.payload->>'deleted','false')<>'true'
"""
MATERIALS = (
    """
    SELECT m.id,c.name,c.component_no,c.disabled,m.unit,m.specification,m.warning_quantity,
           COALESCE(s.production,0) AS production,COALESCE(s.sample,0) AS sample,
           COALESCE(r.quantity,0) AS reserved,GREATEST(COALESCE(s.production,0)-COALESCE(r.quantity,0),0) AS available
    FROM materials m JOIN components c ON c.id=m.component_id
    LEFT JOIN ("""
    + STOCK_TOTALS
    + """) s ON s.material_id=m.id
    LEFT JOIN ("""
    + RESERVED
    + """) r ON r.material_id=m.id
    WHERE m.deleted_at IS NULL AND c.deleted_at IS NULL
"""
)
MOVEMENTS = """
    SELECT a.id,a.created_at,a.location,a.quantity_delta,a.reason,a.reference_type,
           COALESCE(o.status,a.shopify_sync_status) AS sync_status,o.failure,op.operation_no
    FROM admin_inventory_movements a
    LEFT JOIN variants v ON v.id=a.variant_id
    LEFT JOIN LATERAL (
        SELECT status,failure FROM shopify_outbox WHERE batch_key=a.shopify_batch_key
          AND payload->>'target'=v.inventory_item_id
        ORDER BY id DESC LIMIT 1
    ) o ON TRUE
    LEFT JOIN LATERAL (
        SELECT operation_no FROM operation_effective WHERE external_impacts @>
          jsonb_build_array(jsonb_build_object('batch_key',a.shopify_batch_key))
        ORDER BY id DESC LIMIT 1
    ) op ON a.shopify_batch_key IS NOT NULL
"""


class StockCommand(ConfirmedAction):
    request_key: UUID


class MaterialAdjustment(StockCommand):
    batch_id: Id
    location: Location
    delta: Amount
    sample_loss: StrictBool = False


class Transfer(StockCommand):
    batch_id: Id
    source: Location
    quantity: Quantity


class ProductionPreview(BaseModel):
    variant_id: Id
    quantity: int = Field(strict=True, ge=1, le=500)


class ActualUse(BaseModel):
    material_id: Id
    quantity: Quantity


class Production(StockCommand, ProductionPreview):
    preview_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    actual: list[ActualUse] = Field(min_length=1, max_length=100)
    acknowledge_incomplete: StrictBool = False
    production_cost_minor: int | None = Field(
        default=None, strict=True, ge=0, le=10**12
    )


class FinishedAdjustment(StockCommand):
    variant_id: Id
    batch_id: Id
    delta: int = Field(strict=True, ge=-MAX_AVAILABLE, le=MAX_AVAILABLE)


class Count(StockCommand):
    variant_id: Id
    expected: int = Field(strict=True, ge=-(2**31), le=MAX_AVAILABLE)
    observed_at: datetime
    quantity: int = Field(strict=True, ge=0, le=MAX_AVAILABLE)


class BatchCost(ConfirmedAction):
    version: Id
    production_cost_minor: int = Field(strict=True, ge=0, le=10**12)


def permissions(auth, user):
    grants = access(auth, user, "inventory")
    return {
        "can_write": workspace.allowed(user, grants, "inventory", write=True),
        "can_view_cost": "field.cost" in grants,
    }


def location():
    return os.environ.get("ORFATE_SHOPIFY_LOCATION_ID", "")


def list_result(rows, rights):
    return {
        "items": rows[:50],
        "before": rows[49]["id"] if len(rows) > 50 else None,
    } | rights


@router.get("/products")
def products(
    auth: Auth,
    user: Staff,
    before: int | None = None,
    search: Annotated[str, Query(max_length=120)] = "",
):
    rights = permissions(auth, user)
    with auth.connect() as connection:
        rows = connection.execute(
            VARIANTS
            + """
            AND v.id<%s AND position(lower(%s) IN lower(p.product_code||' '||v.sku||' '||COALESCE(m.payload->>'title','')))>0
            ORDER BY v.id DESC LIMIT 51
        """,
            (location(), before if before is not None else 2**63 - 1, search.strip()),
        ).fetchall()
    return list_result(rows, rights)


@router.get("/materials")
def materials(
    auth: Auth,
    user: Staff,
    before: int | None = None,
    search: Annotated[str, Query(max_length=120)] = "",
):
    rights = permissions(auth, user)
    with auth.connect() as connection:
        rows = connection.execute(
            MATERIALS
            + """
            AND m.id<%s AND position(lower(%s) IN lower(c.component_no||' '||c.name))>0
            ORDER BY m.id DESC LIMIT 51
        """,
            (before if before is not None else 2**63 - 1, search.strip()),
        ).fetchall()
    return list_result(rows, rights)


@router.get("/variants/{variant_id:int}")
def finished(variant_id: int, auth: Auth, user: Staff):
    rights = permissions(auth, user)
    with auth.connect() as connection:
        row = connection.execute(
            VARIANTS + " AND v.id=%s", (location(), variant_id)
        ).fetchone()
        if not row:
            raise ApiError("not_found")
        batches = connection.execute(
            """
            SELECT b.id,b.version,b.batch_no,b.quantity,b.production_cost_minor,b.currency,b.stocked_at,
                   pcs.amount AS piece_count,pcs.first_piece,pcs.last_piece
            FROM product_batches b CROSS JOIN LATERAL (
                SELECT count(*) AS amount,(array_agg(piece_no ORDER BY id))[1] AS first_piece,
                    (array_agg(piece_no ORDER BY id DESC))[1] AS last_piece
                FROM pieces WHERE product_batch_id=b.id AND deleted_at IS NULL
            ) pcs
            WHERE b.variant_id=%s AND b.deleted_at IS NULL ORDER BY b.id DESC LIMIT 100
        """,
            (variant_id,),
        ).fetchall()
        if not rights["can_view_cost"]:
            for batch in batches:
                batch.pop("production_cost_minor")
                batch.pop("currency")
        movements = connection.execute(
            MOVEMENTS + " WHERE a.variant_id=%s ORDER BY a.id DESC LIMIT 100",
            (variant_id,),
        ).fetchall()
        counts = connection.execute(
            """
            SELECT a.id,a.created_at,a.reason,a.result,o.status,o.failure
            FROM inventory_actions a JOIN shopify_outbox o ON a.shopify_batch_key=o.batch_key
            WHERE a.variant_id=%s AND a.kind='count' ORDER BY a.id DESC LIMIT 30
        """,
            (variant_id,),
        ).fetchall()
    return row | rights | {"batches": batches, "movements": movements, "counts": counts}


@router.get("/materials/{material_id:int}")
def material(material_id: int, auth: Auth, user: Staff):
    rights = permissions(auth, user)
    with auth.connect() as connection:
        row = connection.execute(MATERIALS + " AND m.id=%s", (material_id,)).fetchone()
        if not row:
            raise ApiError("not_found")
        batches = connection.execute(
            """
            SELECT b.id,b.received_on,COALESCE(sum(s.quantity) FILTER (WHERE s.location='production'),0) AS production,
                   COALESCE(sum(s.quantity) FILTER (WHERE s.location='sample'),0) AS sample
            FROM material_batches b LEFT JOIN material_stock s ON s.batch_id=b.id AND s.deleted_at IS NULL
            WHERE b.material_id=%s AND b.deleted_at IS NULL GROUP BY b.id ORDER BY b.id DESC LIMIT 100
        """,
            (material_id,),
        ).fetchall()
        movements = connection.execute(
            MOVEMENTS
            + """
            JOIN material_batches b ON a.material_batch_id=b.id
            WHERE b.material_id=%s ORDER BY a.id DESC LIMIT 100
        """,
            (material_id,),
        ).fetchall()
    return row | rights | {"batches": batches, "movements": movements}


@router.post("/production/preview", dependencies=WRITE)
def preview_production(body: ProductionPreview, auth: Auth, user: Staff):
    access(auth, user, "inventory", write=True)
    with database_engine(auth.config.database_url).connect() as connection:
        return production_preview(connection, body.variant_id, body.quantity)


@router.post("/production", dependencies=WRITE)
def production(body: Production, request: Request, auth: Auth, user: Staff):
    grants = ("field.cost",) if body.production_cost_minor is not None else ()
    access(auth, user, "inventory", write=True, extra=grants)
    actual = {row.material_id: row.quantity for row in body.actual}
    if len(actual) != len(body.actual):
        raise ApiError("validation_failed", {"message": "每种物料请合并为一行。"})
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "inventory.production", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "inventory", extra=grants)
        key = f"inv-production-{body.request_key}"
        return command(
            unit,
            "production",
            body,
            lambda _id: (
                produce(
                    unit,
                    variant_id=body.variant_id,
                    quantity=body.quantity,
                    preview_digest=body.preview_digest,
                    actual=actual,
                    acknowledge_incomplete=body.acknowledge_incomplete,
                    cost=body.production_cost_minor,
                    batch_key=key,
                ),
                key,
            ),
            variant_id=body.variant_id,
        )


@router.post("/materials/adjust", dependencies=WRITE)
def material_adjust(
    body: MaterialAdjustment, request: Request, auth: Auth, user: Staff
):
    access(auth, user, "inventory", write=True)
    if not body.delta:
        raise ApiError("validation_failed")
    if body.sample_loss and (body.location != "sample" or body.delta >= 0):
        raise ApiError(
            "validation_failed", {"message": "样品损耗只能记录样品库的减少。"}
        )
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "inventory.material_adjust", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "inventory")
        return command(
            unit,
            "material_adjust",
            body,
            lambda record: (
                adjust_material(
                    unit,
                    record,
                    body.batch_id,
                    body.location,
                    body.delta,
                    sample_loss=body.sample_loss,
                ),
                None,
            ),
        )


@router.post("/materials/transfer", dependencies=WRITE)
def transfer(body: Transfer, request: Request, auth: Auth, user: Staff):
    access(auth, user, "inventory", write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "inventory.transfer", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "inventory")
        target = "sample" if body.source == "production" else "production"
        return command(
            unit,
            "transfer",
            body,
            lambda record: (
                adjust_material(
                    unit,
                    record,
                    body.batch_id,
                    body.source,
                    -body.quantity,
                    target=target,
                ),
                None,
            ),
        )


@router.post("/finished/adjust", dependencies=WRITE)
def finished_adjust(
    body: FinishedAdjustment, request: Request, auth: Auth, user: Staff
):
    access(auth, user, "inventory", write=True)
    if not body.delta:
        raise ApiError("validation_failed")
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "inventory.finished_adjust", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "inventory")
        key = f"inv-adjust-{body.request_key}"
        return command(
            unit,
            "finished_adjust",
            body,
            lambda record: (
                adjust_finished(
                    unit, record, body.batch_id, body.delta, key, body.variant_id
                ),
                key,
            ),
            variant_id=body.variant_id,
        )


@router.get("/variants/{variant_id:int}/count")
def count_preview(variant_id: int, auth: Auth, user: Staff):
    access(auth, user, "inventory", write=True)
    with database_engine(auth.config.database_url).connect() as connection:
        variant = (
            connection.execute(
                text("""
            SELECT id,inventory_item_id FROM variants WHERE id=:id AND deleted_at IS NULL
        """),
                {"id": variant_id},
            )
            .mappings()
            .first()
        )
        if not variant:
            raise ApiError("not_found")
        _, _, remote = count_baseline(connection, variant)
    return {"expected": remote["quantity"], "observed_at": remote["fetched_at"]}


@router.post("/count", dependencies=WRITE)
def inventory_count(body: Count, request: Request, auth: Auth, user: Staff):
    access(auth, user, "inventory", write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "inventory.count_requested", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "inventory")
        key = f"{COUNT_KEY_PREFIX}{body.request_key}"
        return command(
            unit,
            "count",
            body,
            lambda _id: (submit_count(unit, body, key), key),
            variant_id=body.variant_id,
        )


@router.post("/batches/{batch_id:int}/cost", dependencies=WRITE)
def batch_cost(
    batch_id: int, body: BatchCost, request: Request, auth: Auth, user: Staff
):
    access(auth, user, "inventory", write=True, extra=("field.cost",))
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "inventory.batch_cost", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "inventory", extra=("field.cost",))
        table = service.tables["product_batches"]
        batch = unit.record(table, batch_id)
        if not batch or batch["deleted_at"] is not None:
            raise ApiError("not_found")
        variant = unit.record(
            service.tables["variants"], batch["variant_id"], lock=True
        )
        if not variant:
            raise ApiError("operation_conflict")
        batch = unit.record(table, batch_id, lock=True)
        if batch["version"] != body.version:
            raise ApiError("operation_conflict")
        updated = unit.change(
            table,
            batch_id,
            body.version,
            {
                "production_cost_minor": body.production_cost_minor,
                "currency": batch["currency"] or variant["currency"],
            },
        )
    return {"version": updated["version"]}
