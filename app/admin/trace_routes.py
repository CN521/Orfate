"""Read trace events without exposing restricted objects or raw audit values."""

import base64
import json
import os
from datetime import datetime
from typing import Annotated, Literal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Query

from app.admin import workspace
from app.admin.field_access import FIELD_PERMISSION
from app.admin.routes import Auth, Staff
from app.admin_system.governance import account_access
from app.core.errors import ApiError
from app.core.logging import REDACTED, audit_value
from app.core.trace import digest

router = APIRouter(prefix="/admin/v1")

OBJECT_MODULES = {
    "products": "products",
    "variants": "products",
    "categories": "products",
    "product_compositions": "composition",
    "components": "library",
    "swatches": "library",
    "materials": "library",
    "tags": "library",
    "tag_versions": "library",
    "presets": "library",
    "preset_versions": "library",
    "suppliers": "procurement",
    "purchase_orders": "procurement",
    "purchase_order_lines": "procurement",
    "material_batches": "inventory",
    "material_stock": "inventory",
    "purchase_receipts": "procurement",
    "material_reservations": "inventory",
    "material_batch_color_links": "library",
    "reading_texts": "system",
    "ai_copy_versions": "system",
    "addon_services": "products",
    "custom_orders": "custom_orders",
    "custom_designs": "custom_design",
    "holdings": "customers",
    "stock_movements": "inventory",
    "product_batches": "inventory",
    "inventory_actions": "inventory",
    "pieces": "pieces",
    "piece_cards": "pieces",
    "piece_photos": "pieces",
    "orders": "orders",
    "order_items": "orders",
    "shipments": "orders",
    "aftersales": "aftersales",
    "customers": "customers",
    "profiles": "customers",
    "births": "customers",
    "readings": "customers",
    "merch_rules": "merch_rules",
    "promo_rules": "promotions",
    "coupons": "promotions",
    "settings": "system",
    "staff": "system",
    "staff_permissions": "system",
    "approvals": "system",
    "approval_rules": "system",
    "operations": "system",
    "alerts": "system",
    "shopify_drift": "system",
    "shopify_write_batches": "system",
    "media_files": "products",
    "permission_templates": "system",
}
# Only known, non-personal structured fields are eligible for a value projection.
COMMON_FIELDS = {"status", "version", "deleted_at"}
TABLE_FIELDS = {
    "products": {"published", "attributeless", "category_id", "composition_id"},
    "variants": {
        "product_id",
        "available_quantity",
        "price_minor",
        "compare_at_price_minor",
        "currency",
    },
    "material_batches": {"quantity", "unit_cost_minor", "currency", "supplier_id"},
    "material_stock": {"quantity"},
    "stock_movements": {"quantity_delta", "variant_id"},
    "product_batches": {
        "quantity",
        "product_id",
        "variant_id",
        "production_cost_minor",
        "currency",
    },
    "inventory_actions": {"variant_id"},
    "purchase_orders": {"supplier_id", "currency"},
    "purchase_order_lines": {
        "quantity",
        "unit_price_minor",
        "purchase_price_minor",
        "variant_id",
    },
    "purchase_receipts": {"quantity"},
    "order_items": {"variant_id", "unit_price_minor"},
    "orders": {"currency"},
    "staff_permissions": {"effective_at"},
    "merch_rules": {"dimension", "weight", "starts_at", "ends_at"},
    "promo_rules": {"starts_at", "ends_at"},
    "materials": {"warning_quantity"},
}
ACCOUNT_OBJECTS = {"staff", "staff_permissions", "permission_templates"}
GOVERNANCE_OBJECTS = {"approvals", "approval_rules", "operations", "alerts"}
DOCUMENT_TYPES = {"operation", "batch", "approval", "undo", "drift", "request", "alert"}


def value_for(table, field, value, granted):
    if field is None:
        return None
    group = FIELD_PERMISSION.get(field)
    if group and group not in granted:
        return "无权查看"
    if table not in OBJECT_MODULES or field not in COMMON_FIELDS | TABLE_FIELDS.get(
        table, set()
    ):
        return "无权查看"
    if isinstance(value, (dict, list)):
        return REDACTED
    if isinstance(value, str) and field not in {
        "status",
        "currency",
        "dimension",
        "deleted_at",
        "effective_at",
        "starts_at",
        "ends_at",
    }:
        # Decimal values may be encoded as strings; reject arbitrary text.
        try:
            float(value)
        except ValueError:
            return REDACTED
    return audit_value(value, field)


def cursor_cipher(auth, user):
    return AESGCM(digest(auth.config.mfa_key, "cursor", str(user["id"]).encode()))


def encode_cursor(auth, user, event):
    nonce = os.urandom(12)
    encoded = json.dumps([event["occurred_at"].isoformat(), event["id"]]).encode()
    return base64.urlsafe_b64encode(
        nonce + cursor_cipher(auth, user).encrypt(nonce, encoded, b"trace-cursor")
    ).decode()


def decode_cursor(auth, user, cursor):
    try:
        encoded = base64.urlsafe_b64decode(cursor)
        stamp, event_id = json.loads(
            cursor_cipher(auth, user).decrypt(
                encoded[:12], encoded[12:], b"trace-cursor"
            )
        )
        return datetime.fromisoformat(stamp), int(event_id)
    except (ValueError, InvalidTag, TypeError) as error:
        raise ApiError("validation_failed") from error


@router.get("/trace")
def trace(
    auth: Auth,
    user: Staff,
    object_type: Annotated[str | None, Query(max_length=64)] = None,
    object_id: Annotated[int | None, Query(gt=0)] = None,
    actor_type: Literal["staff", "customer", "system", "external", "unknown"]
    | None = None,
    actor_id: Annotated[int | None, Query(gt=0)] = None,
    document_type: Annotated[str | None, Query(max_length=64)] = None,
    document_ref: Annotated[
        str | None, Query(pattern=r"^[a-zA-Z0-9_-]{1,128}$")
    ] = None,
    cursor: Annotated[str | None, Query(max_length=512)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    if (
        (object_type is None) != (object_id is None)
        or (document_type is None) != (document_ref is None)
        or (actor_id is not None and actor_type is None)
        or not any((object_type, actor_type, document_type))
    ):
        raise ApiError("validation_failed")
    empty = {"items": [], "next": None}
    with auth.connect() as connection:
        granted = workspace.permissions(connection, user)
        privileged = user["level"] == "super_admin"
        allowed_objects = [
            table
            for table, module in OBJECT_MODULES.items()
            if (
                account_access(user, granted)
                if table in ACCOUNT_OBJECTS
                else privileged
                if table in GOVERNANCE_OBJECTS
                else workspace.allowed(user, granted, module)
            )
        ]
        if object_type and object_type not in allowed_objects:
            return empty
        if document_type and document_type not in DOCUMENT_TYPES:
            return empty
        if (
            actor_type
            and not privileged
            and (actor_type != "staff" or actor_id != user["id"])
        ):
            return empty
        clauses = []
        params = []
        if not privileged:
            # A mixed-object event must not leak inaccessible objects through filters,
            # ordering or the page boundary. Own no-object security actions are visible.
            clauses.append("""NOT EXISTS (SELECT 1 FROM trace_event_objects o
                WHERE o.event_id=e.id AND NOT (o.object_type=ANY(%s)))""")
            params.append(allowed_objects)
            clauses.append("""(e.actor_type='staff' AND e.actor_id=%s OR
                EXISTS (SELECT 1 FROM trace_event_objects o WHERE o.event_id=e.id))""")
            params.append(user["id"])
            if document_type:
                # Only own documents outside the super-admin governance boundary.
                clauses.append("e.actor_type='staff' AND e.actor_id=%s")
                params.append(user["id"])
        if object_type:
            clauses.append("""EXISTS (SELECT 1 FROM trace_event_objects o
                WHERE o.event_id=e.id AND o.object_type=%s AND o.object_id=%s)""")
            params.extend((object_type, str(object_id)))
        if actor_type:
            clauses.append("e.actor_type=%s")
            params.append(actor_type)
        if actor_id is not None:
            clauses.append("e.actor_id=%s")
            params.append(actor_id)
        if document_type:
            clauses.append("""EXISTS (SELECT 1 FROM trace_event_documents d
                WHERE d.event_id=e.id AND d.document_type=%s AND d.document_ref=%s)""")
            params.extend((document_type, document_ref))
        if cursor:
            before_time, before_id = decode_cursor(auth, user, cursor)
            clauses.append("(e.occurred_at,e.id)<(%s,%s)")
            params.extend((before_time, before_id))
        events = connection.execute(
            """SELECT id,event_no,occurred_at,actor_type,actor_id,action,result,source,
                result_code,reason_code FROM admin_trace_events e WHERE """
            + " AND ".join(clauses)
            + " ORDER BY occurred_at DESC,id DESC LIMIT %s",
            (*params, limit + 1),
        ).fetchall()
        for event in events[:limit]:
            rows = connection.execute(
                """SELECT o.object_type,o.object_id,o.relation,o.field_name,h.old_value,h.new_value
                    FROM trace_event_objects o LEFT JOIN admin_change_audit h ON h.id=o.change_history_id
                    WHERE o.event_id=%s ORDER BY o.id""",
                (event["id"],),
            ).fetchall()
            event["objects"] = [
                row
                | {
                    key: value_for(
                        row["object_type"], row["field_name"], row[key], granted
                    )
                    for key in ("old_value", "new_value")
                }
                for row in rows
                if row["object_type"] in allowed_objects
            ]
            if privileged or (event["actor_type"], event["actor_id"]) == (
                "staff",
                user["id"],
            ):
                event["documents"] = connection.execute(
                    "SELECT document_type,document_ref FROM trace_event_documents WHERE event_id=%s ORDER BY document_type,document_ref",
                    (event["id"],),
                ).fetchall()
            else:
                event["actor_id"] = None
                event["documents"] = []
        page = events[:limit]
        next_page = (
            {"cursor": encode_cursor(auth, user, page[-1])}
            if len(events) > limit
            else None
        )
        for event in page:
            event.pop("id")
        return {"items": page, "next": next_page}
