import os
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import insert, select, text
from sqlalchemy.exc import IntegrityError

from app.admin import workspace
from app.admin.field_access import project_fields
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin.runtime import action_service as configured_service
from app.admin_system.governance import current_grants
from app.core.errors import ApiError
from app.core.service import Actor
from app.core.trace import append_event
from app.inventory.stock import available_after, queue_delta, shopify_stock

router = APIRouter(prefix="/admin/v1/procurement")
MAX_UNITS = Decimal(1000000000)


class SupplierInput(ConfirmedAction):
    name: str = Field(min_length=1, max_length=120)
    location: str | None = Field(default=None, max_length=120)
    lead_time_days: int | None = Field(default=None, ge=0, le=3650)
    minimum_order_quantity: Decimal | None = Field(default=None, ge=0, le=MAX_UNITS)
    payment_method: str | None = Field(default=None, max_length=120)
    quality_notes: str | None = Field(default=None, max_length=500)
    contact: str | None = Field(default=None, max_length=500)
    version: int | None = Field(default=None, gt=0)


class OrderLine(BaseModel):
    material_id: int | None = Field(default=None, gt=0)
    variant_id: int | None = Field(default=None, gt=0)
    quantity: Decimal = Field(gt=0, le=MAX_UNITS, decimal_places=6)
    unit_price_minor: int = Field(ge=0, le=10**12)
    currency: str = Field(pattern="^[A-Z]{3}$")
    expected_on: date | None = None


class OrderInput(ConfirmedAction):
    supplier_id: int = Field(gt=0)
    expected_on: date | None = None
    attachments: list[int] = Field(default_factory=list, max_length=20)
    lines: list[OrderLine] = Field(min_length=1, max_length=100)


class OrderState(ConfirmedAction):
    status: Literal["ordered", "cancelled"]
    version: int = Field(gt=0)


class ReceiptInput(ConfirmedAction):
    receipt_key: UUID
    quantity: Decimal = Field(gt=0, le=MAX_UNITS, decimal_places=6)
    location: Literal["production", "sample"]
    inspection: str = Field(min_length=1, max_length=500)
    color_status: Literal["none", "linked", "measure"] = "none"
    swatch_id: int | None = Field(default=None, gt=0)


def access(auth, user, module, *, write=False, extra=()):
    with auth.connect() as connection:
        grants = workspace.permissions(connection, user)
        if (
            not workspace.allowed(user, grants, module, write=write)
            or set(extra) - grants
        ):
            raise ApiError("forbidden")
    return grants


def verify_operator(unit, user, module, *, extra=()):
    staff = unit.record(unit.service.tables["staff"], user["id"], lock=True)
    if (
        not staff
        or staff["version"] != user["version"]
        or staff["deleted_at"] is not None
        or staff["status"] != "active"
    ):
        raise ApiError("login_required")
    grants = set(current_grants(unit, user["id"]).keys())
    if staff["level"] == "super_admin":
        grants |= workspace.SUPER_ADMIN_OPERATIONAL_FIELDS
    if not workspace.allowed(staff, grants, module, write=True) or set(extra) - grants:
        raise ApiError("forbidden")


def active(unit, name, record_id, *, lock=True):
    row = unit.record(unit.service.tables[name], record_id, lock=lock)
    if not row or row.get("deleted_at") is not None:
        raise ApiError("not_found")
    return row


@router.get("/orders")
def orders(auth: Auth, user: Staff, before: int | None = None):
    grants = access(auth, user, "procurement")
    with auth.connect() as connection:
        rows = connection.execute(
            """
            SELECT id, version, purchase_order_no, supplier_id, status, expected_on
            FROM purchase_orders WHERE deleted_at IS NULL AND id<%s ORDER BY id DESC LIMIT 100
        """,
            (before or 2**63 - 1,),
        ).fetchall()
    return [project_fields(row, fields=row, granted=grants) for row in rows]


@router.get("/orders/{order_id}")
def order_detail(order_id: int, auth: Auth, user: Staff):
    grants = access(auth, user, "procurement")
    with auth.connect() as connection:
        row = connection.execute(
            """
            SELECT id, version, purchase_order_no, supplier_id, status, expected_on, attachments
            FROM purchase_orders WHERE id=%s AND deleted_at IS NULL
        """,
            (order_id,),
        ).fetchone()
        if not row:
            raise ApiError("not_found")
        lines = connection.execute(
            """
            SELECT l.id, l.material_id, l.variant_id, l.quantity, l.received_quantity,
                   l.unit_price_minor, l.currency, l.expected_on, v.sku, c.name AS component
            FROM purchase_order_lines l LEFT JOIN variants v ON v.id=l.variant_id
            LEFT JOIN materials m ON m.id=l.material_id LEFT JOIN components c ON c.id=m.component_id
            WHERE l.purchase_order_id=%s AND l.deleted_at IS NULL ORDER BY l.id
        """,
            (order_id,),
        ).fetchall()
        receipts = connection.execute(
            """
            SELECT r.id, r.purchase_order_line_id, r.quantity, r.location, r.inspection,
                   r.color_status, r.swatch_id, r.material_batch_id, r.product_batch_id, r.created_at
            FROM purchase_receipts r JOIN purchase_order_lines l ON l.id=r.purchase_order_line_id
            WHERE l.purchase_order_id=%s AND l.deleted_at IS NULL ORDER BY r.id DESC
        """,
            (order_id,),
        ).fetchall()
    return project_fields(row, fields=row, granted=grants) | {
        "lines": [project_fields(line, fields=line, granted=grants) for line in lines],
        "receipts": receipts,
    }


@router.get("/options")
def options(auth: Auth, user: Staff):
    grants = access(auth, user, "procurement")
    with auth.connect() as connection:
        materials = connection.execute("""
            SELECT m.id, c.name, m.specification, m.unit FROM materials m JOIN components c ON c.id=m.component_id
            WHERE c.deleted_at IS NULL AND m.deleted_at IS NULL ORDER BY c.name, m.id LIMIT 500
        """).fetchall()
        variants = connection.execute("""
            SELECT v.id, v.sku, p.product_code FROM variants v JOIN products p ON p.id=v.product_id
            WHERE p.deleted_at IS NULL AND v.deleted_at IS NULL ORDER BY v.sku LIMIT 500
        """).fetchall()
        swatches = connection.execute(
            "SELECT id, swatch_no FROM swatches WHERE deleted_at IS NULL ORDER BY swatch_no LIMIT 500"
        ).fetchall()
    return {
        "materials": materials,
        "variants": variants,
        "swatches": swatches,
        "can_create_order": set(grants) >= {"field.supplier", "field.cost"}
        and workspace.allowed(user, grants, "procurement", write=True),
        "can_view_suppliers": "field.supplier" in grants,
        "can_write": workspace.allowed(user, grants, "procurement", write=True),
    }


@router.get("/suppliers")
def suppliers(auth: Auth, user: Staff):
    grants = access(auth, user, "procurement", extra={"field.supplier"})
    with auth.connect() as connection:
        rows = connection.execute("""
            SELECT id, version, name, location, lead_time_days, minimum_order_quantity, payment_method, quality_notes
            FROM suppliers WHERE deleted_at IS NULL ORDER BY name LIMIT 500
        """).fetchall()
    return [project_fields(row, fields=row, granted=grants) for row in rows]


@router.get("/suppliers/{supplier_id}")
def supplier_detail(supplier_id: int, request: Request, auth: Auth, user: Staff):
    access(auth, user, "procurement", extra={"field.supplier"})
    with auth.connect() as connection:
        row = connection.execute(
            """
            SELECT id, version, name, location, lead_time_days, minimum_order_quantity,
                   payment_method, quality_notes, contact_enc FROM suppliers
            WHERE id=%s AND deleted_at IS NULL
        """,
            (supplier_id,),
        ).fetchone()
        if not row:
            raise ApiError("not_found")
        orders = connection.execute(
            """
            SELECT id, purchase_order_no, status, expected_on FROM purchase_orders
            WHERE supplier_id=%s AND deleted_at IS NULL ORDER BY id DESC LIMIT 100
        """,
            (supplier_id,),
        ).fetchall()
        sealed = row.pop("contact_enc")
        if sealed is not None:
            service = configured_service(request, auth)
            if not service:
                raise ApiError("service_paused")
            try:
                row["contact"] = service.cipher.decrypt(
                    "supplier_contact",
                    "suppliers",
                    "contact_enc",
                    supplier_id,
                    sealed,
                ).decode()
            except LookupError as error:
                raise ApiError("service_paused") from error
            connection.execute(
                """
                INSERT INTO access_log (staff_id, accessed_at, action, object_ref)
                VALUES (%s, now(), 'supplier.contact.view', %s)
            """,
                (user["id"], f"supplier:{supplier_id}"),
            )
            append_event(
                connection,
                "staff",
                user["id"],
                "supplier.contact.view",
                objects=[("suppliers", supplier_id, None, None)],
            )
    return row | {"orders": orders}


@router.post("/suppliers", dependencies=WRITE)
@router.post("/suppliers/{supplier_id}", dependencies=WRITE)
def new_supplier(
    body: SupplierInput,
    request: Request,
    auth: Auth,
    user: Staff,
    supplier_id: int | None = None,
):
    required = {"field.supplier"}
    access(auth, user, "procurement", write=True, extra=required)
    if not body.name.strip():
        raise ApiError("validation_failed")
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "procurement.supplier", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "procurement", extra=required)
        table = service.tables["suppliers"]
        values = body.model_dump(
            exclude={"reason", "reauthentication", "contact", "version"}
        ) | {"name": body.name.strip()}
        if supplier_id is None:
            row = unit.create(table, values)
        else:
            old = active(unit, "suppliers", supplier_id)
            if old["version"] != body.version:
                raise ApiError("operation_conflict")
            row = unit.change(table, supplier_id, body.version, values)
        if "contact" in body.model_fields_set:
            contact = body.contact.strip() if body.contact else ""
            try:
                sealed = (
                    service.cipher.encrypt(
                        "supplier_contact",
                        "suppliers",
                        "contact_enc",
                        row["id"],
                        contact.encode(),
                    )
                    if contact
                    else None
                )
            except LookupError as error:
                raise ApiError("service_paused") from error
            row = unit.change(table, row["id"], row["version"], {"contact_enc": sealed})
    return {"id": row["id"], "version": row["version"]}


@router.post("/orders", dependencies=WRITE)
def new_order(body: OrderInput, request: Request, auth: Auth, user: Staff):
    required = {"field.supplier", "field.cost"}
    access(auth, user, "procurement", write=True, extra=required)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "procurement.draft", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "procurement", extra=required)
        active(unit, "suppliers", body.supplier_id)
        for attachment in set(body.attachments):
            active(unit, "media_files", attachment, lock=False)
        order = unit.create(
            service.tables["purchase_orders"],
            {
                "purchase_order_no": "PO-" + uuid4().hex.upper(),
                "supplier_id": body.supplier_id,
                "status": "draft",
                "expected_on": body.expected_on,
                "attachments": sorted(set(body.attachments)),
            },
        )
        for line in body.lines:
            if (line.material_id is None) == (line.variant_id is None):
                raise ApiError("validation_failed")
            if line.variant_id is not None:
                if line.quantity != line.quantity.to_integral_value():
                    raise ApiError("validation_failed")
                active(unit, "variants", line.variant_id, lock=False)
            else:
                active(unit, "materials", line.material_id, lock=False)
            unit.create(
                service.tables["purchase_order_lines"],
                line.model_dump() | {"purchase_order_id": order["id"]},
            )
    return {"id": order["id"], "purchase_order_no": order["purchase_order_no"]}


@router.post("/orders/{order_id}/status", dependencies=WRITE)
def order_status(
    order_id: int, body: OrderState, request: Request, auth: Auth, user: Staff
):
    access(auth, user, "procurement", write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "procurement.status", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "procurement")
        order = active(unit, "purchase_orders", order_id)
        allowed = {
            "draft": {"ordered", "cancelled"},
            "ordered": {"cancelled"},
            "partial": {"cancelled"},
        }
        if order["version"] != body.version or body.status not in allowed.get(
            order["status"], ()
        ):
            raise ApiError("operation_conflict")
        unit.change(
            service.tables["purchase_orders"],
            order_id,
            body.version,
            {"status": body.status},
        )
    return {"status": body.status}


def receive_batch(unit, order, line, body):
    tables = unit.service.tables
    if line["material_id"] is not None:
        baseline = (
            active(unit, "swatches", body.swatch_id, lock=False)["samples_xyz"]
            if body.swatch_id
            else None
        )
        if body.color_status == "linked" and not baseline:
            raise ApiError("validation_failed")
        batch = unit.create(
            tables["material_batches"],
            {
                "material_id": line["material_id"],
                "supplier_id": order["supplier_id"],
                "purchase_order_id": order["id"],
                "unit_cost_minor": line["unit_price_minor"],
                "currency": line["currency"],
                "received_on": unit.now.date(),
                "quantity": body.quantity,
                "swatch_id": body.swatch_id,
                "spot_check_baseline": baseline,
            },
        )
        unit.create(
            tables["material_stock"],
            {
                "batch_id": batch["id"],
                "location": body.location,
                "quantity": body.quantity,
            },
        )
        return {"material_batch_id": batch["id"]}, {
            "material_batch_id": batch["id"],
            "location": body.location,
        }

    if (
        body.location != "production"
        or body.color_status != "none"
        or body.quantity != body.quantity.to_integral_value()
    ):
        raise ApiError("validation_failed")
    variant = active(unit, "variants", line["variant_id"])
    active(unit, "products", variant["product_id"], lock=False)
    quantity = int(body.quantity)
    movement = {"variant_id": variant["id"], "shopify_sync_status": "pending"}
    if variant["inventory_item_id"] and os.environ.get("ORFATE_SHOPIFY_LOCATION_ID"):
        item, location, remote = shopify_stock(unit.connection, variant)
        available = available_after(variant, remote["quantity"], quantity)
        key = f"purchase-{body.receipt_key}"
        queue_delta(unit, item, location, quantity, key)
        movement |= {
            "location": location,
            "shopify_sync_status": "queued",
            "shopify_batch_key": key,
        }
    else:
        available = available_after(variant, 0, quantity)
    batch = unit.create(
        tables["product_batches"],
        {
            "batch_no": "PB-" + uuid4().hex.upper(),
            "product_id": variant["product_id"],
            "variant_id": variant["id"],
            "quantity": quantity,
            "production_cost_minor": line["unit_price_minor"],
            "currency": line["currency"],
            "stocked_at": unit.now,
        },
    )
    unit.change(
        tables["variants"],
        variant["id"],
        variant["version"],
        {"available_quantity": available},
    )
    return {"product_batch_id": batch["id"]}, movement


def prior_receipt(unit, line_id, body):
    table = unit.service.tables["purchase_receipts"]
    prior = (
        unit.connection.execute(
            select(table).where(table.c.receipt_key == str(body.receipt_key))
        )
        .mappings()
        .first()
    )
    if prior and (
        prior["recorded_by"],
        prior["purchase_order_line_id"],
        prior["quantity"],
        prior["location"],
        prior["inspection"],
        prior["color_status"],
        prior["swatch_id"],
    ) != (
        unit.actor.record_id,
        line_id,
        body.quantity,
        body.location,
        body.inspection.strip(),
        body.color_status,
        body.swatch_id,
    ):
        raise ApiError("idempotency_conflict")
    return prior


@router.post("/orders/{order_id}/lines/{line_id}/receive", dependencies=WRITE)
def receive(
    order_id: int,
    line_id: int,
    body: ReceiptInput,
    request: Request,
    auth: Auth,
    user: Staff,
):
    access(auth, user, "procurement", write=True)
    if not body.inspection.strip() or (body.color_status == "linked") != (
        body.swatch_id is not None
    ):
        raise ApiError("validation_failed")
    service = action_service(request, auth, user, body)
    try:
        with service.transaction(
            Actor("staff", user["id"]), "procurement.receive", reason=body.reason
        ) as unit:
            verify_operator(unit, user, "procurement")
            tables = service.tables
            order = active(unit, "purchase_orders", order_id)
            line = active(unit, "purchase_order_lines", line_id)
            if line["purchase_order_id"] != order_id:
                raise ApiError("not_found")
            unit.connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": str(body.receipt_key)},
            )
            if prior := prior_receipt(unit, line_id, body):
                return {"id": prior["id"], "status": order["status"]}
            total = line["received_quantity"] + body.quantity
            if (
                order["status"] not in {"ordered", "partial"}
                or total > line["quantity"]
            ):
                raise ApiError("operation_conflict")
            batch, movement = receive_batch(unit, order, line, body)
            receipt = unit.create(
                tables["purchase_receipts"],
                {
                    "receipt_key": str(body.receipt_key),
                    "purchase_order_line_id": line_id,
                    "quantity": body.quantity,
                    "location": body.location,
                    "inspection": body.inspection.strip(),
                    "color_status": body.color_status,
                    "swatch_id": body.swatch_id,
                    "recorded_by": user["id"],
                    **batch,
                },
            )
            unit.connection.execute(
                insert(tables["stock_movements"])
                .inline()
                .values(
                    **movement,
                    quantity_delta=body.quantity,
                    reason=body.reason,
                    reference_type="purchase_receipt",
                    reference_id=receipt["id"],
                )
            )
            lines = tables["purchase_order_lines"]
            unit.change(lines, line_id, line["version"], {"received_quantity": total})
            unfinished = unit.connection.scalar(
                select(lines.c.id)
                .where(
                    lines.c.purchase_order_id == order_id,
                    lines.c.deleted_at.is_(None),
                    lines.c.received_quantity < lines.c.quantity,
                )
                .limit(1)
            )
            status = "partial" if unfinished is not None else "received"
            unit.change(
                tables["purchase_orders"],
                order_id,
                order["version"],
                {"status": status},
            )
    except IntegrityError as error:
        raise ApiError("operation_conflict") from error
    return {"id": receipt["id"], "status": status}
