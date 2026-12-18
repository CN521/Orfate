"""Admin customer and profile routes with strict field-group filtering and sensitive action audits."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.admin import workspace
from app.admin.procurement_routes import access, verify_operator
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin_system.governance import current_grants
from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.core.service import Actor

router = APIRouter(prefix="/admin/v1/customers")


def _mask_birth(birth_md: str | None, decrypted: dict | None = None) -> str | None:
    if decrypted and isinstance(decrypted.get("birth"), dict):
        b = decrypted["birth"]
        year = str(b.get("year", ""))
        month = b.get("month")
        day = b.get("day")
        if len(year) == 4 and isinstance(month, int) and isinstance(day, int):
            return f"{year[:2]}**-{month:02d}-{day:02d} **:**"
    if birth_md and len(birth_md) == 4 and birth_md.isdigit():
        return f"****-{birth_md[:2]}-{birth_md[2:]} **:**"
    return None


@router.get("")
def list_customers(
    auth: Auth,
    user: Staff,
    q: Annotated[str, Query(max_length=80)] = "",
    status: Literal["active", "deleted", "all"] = "active",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    grants = access(auth, user, "customers")
    term = q.strip()
    clauses = ["TRUE"]
    params: list = []
    if status != "all":
        clauses.append("c.status = %s")
        params.append(status)
    if term:
        clauses.append(
            "(c.orfate_customer_id = %s OR c.handle ILIKE %s OR c.display_name ILIKE %s)"
        )
        like = f"%{term}%"
        params.extend([term, like, like])
    params.append(limit)
    with auth.connect() as connection:
        rows = connection.execute(
            f"""
            SELECT c.id, c.orfate_customer_id, c.display_name, c.handle, c.lang,
                   c.status, c.onboarded_at, c.last_login_at, c.created_at, c.deleted_at,
                   (SELECT count(*) FROM profiles p
                    WHERE p.owner_customer_id = c.id AND p.deleted_at IS NULL) AS profile_count,
                   (SELECT count(*) FROM orders o
                    WHERE o.customer_id = c.id AND o.deleted_at IS NULL) AS order_count
            FROM customers c
            WHERE {" AND ".join(clauses)}
            ORDER BY c.id DESC
            LIMIT %s
            """,
            params,
        ).fetchall()
    return {
        "items": rows,
        "has_birth_field": "field.birth" in grants,
        "has_contact_field": "field.contact" in grants,
        "can_view_full_birth": "field.birth" in grants
        and "action.birth.full" in grants,
        "can_delete": workspace.allowed(user, grants, "customers", write=True)
        and "action.customer.delete" in grants,
    }


@router.get("/{customer_id:int}")
def customer_detail(customer_id: int, auth: Auth, user: Staff):
    grants = access(auth, user, "customers")
    with auth.connect() as connection:
        row = connection.execute(
            """
            SELECT id, orfate_customer_id, display_name, handle, lang, status,
                   onboarded_at, last_login_at, created_at, deleted_at
            FROM customers WHERE id = %s
            """,
            (customer_id,),
        ).fetchone()
        if row is None:
            raise ApiError("not_found")
        profiles = connection.execute(
            """
            SELECT p.id, p.profile_no, p.is_self, p.remark, p.relation_tag,
                   p.source, p.reminder_birthday, p.reminder_change, p.birth_md,
                   p.deleted_at, (b.id IS NOT NULL) AS has_birth,
                   r.engine_version, r.mode, r.valid_until, r.computed_at
            FROM profiles p
            LEFT JOIN births b ON b.profile_id = p.id
            LEFT JOIN readings r ON r.profile_id = p.id AND r.is_current
            WHERE p.owner_customer_id = %s
            ORDER BY p.is_self DESC, p.id ASC
            """,
            (customer_id,),
        ).fetchall()
        orders = connection.execute(
            """
            SELECT order_no, group_no, type, status, total_minor, currency, created_at
            FROM orders
            WHERE customer_id = %s AND deleted_at IS NULL
            ORDER BY id DESC LIMIT 50
            """,
            (customer_id,),
        ).fetchall()
        holdings = connection.execute(
            """
            SELECT h.id, pc.piece_no, h.source, h.started_at, h.ended_at
            FROM holdings h
            JOIN pieces pc ON pc.id = h.piece_id
            WHERE h.owner_customer_id = %s AND h.deleted_at IS NULL
            ORDER BY h.id DESC LIMIT 50
            """,
            (customer_id,),
        ).fetchall()
        consents = connection.execute(
            """
            SELECT channel, type, granted, recorded_at, source, text_version
            FROM consents
            WHERE customer_id = %s
            ORDER BY recorded_at DESC, id DESC LIMIT 20
            """,
            (customer_id,),
        ).fetchall()

    has_birth = "field.birth" in grants
    projected_profiles = []
    for p in profiles:
        item = {
            "id": p["id"],
            "profile_no": p["profile_no"],
            "is_self": p["is_self"],
            "remark": p["remark"],
            "relation_tag": p["relation_tag"],
            "source": p["source"],
            "reminder_birthday": p["reminder_birthday"],
            "reminder_change": p["reminder_change"],
            "deleted_at": p["deleted_at"],
            "has_birth": p["has_birth"],
            "engine_version": p["engine_version"],
            "mode": p["mode"],
            "valid_until": p["valid_until"],
            "computed_at": p["computed_at"],
        }
        if has_birth:
            item["birth_masked"] = _mask_birth(p["birth_md"])
        projected_profiles.append(item)

    return {
        "customer": row,
        "profiles": projected_profiles,
        "orders": orders,
        "holdings": holdings,
        "consents": consents,
        "has_birth_field": has_birth,
        "has_contact_field": "field.contact" in grants,
        "can_view_full_birth": has_birth and "action.birth.full" in grants,
        "can_delete": workspace.allowed(user, grants, "customers", write=True)
        and "action.customer.delete" in grants,
    }


@router.post(
    "/{customer_id:int}/profiles/{profile_id:int}/birth-full", dependencies=WRITE
)
def view_full_birth(
    customer_id: int,
    profile_id: int,
    body: ConfirmedAction,
    request: Request,
    auth: Auth,
    user: Staff,
):
    grants = access(auth, user, "customers")
    if "field.birth" not in grants or "action.birth.full" not in grants:
        raise ApiError("forbidden")
    service = action_service(request, auth, user, body)
    crypto = configured_crypto()
    with service.transaction(
        Actor("staff", user["id"]), "customer.birth.full_view", reason=body.reason
    ) as unit:
        staff = unit.record(unit.service.tables["staff"], user["id"], lock=True)
        if (
            not staff
            or staff["deleted_at"] is not None
            or staff["status"] != "active"
            or staff["version"] != user["version"]
        ):
            raise ApiError("login_required")
        live_grants = set(current_grants(unit, staff["id"]))
        if (
            not workspace.allowed(staff, live_grants, "customers", write=False)
            or {"field.birth", "action.birth.full"} - live_grants
        ):
            raise ApiError("forbidden")
        row = (
            unit.connection.execute(
                text("""
                SELECT c.orfate_customer_id, b.profile_id, p.profile_no, b.birth_enc
                FROM customers c
                JOIN profiles p ON p.owner_customer_id = c.id
                JOIN births b ON b.profile_id = p.id
                WHERE c.id = :cid AND p.id = :pid
                  AND c.deleted_at IS NULL AND p.deleted_at IS NULL
                """),
                {"cid": customer_id, "pid": profile_id},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ApiError("not_found")
        unit.trace_objects.extend(
            [
                ("customers", customer_id, None, None),
                ("profiles", profile_id, None, None),
            ]
        )
        # Storefront writes bind the ciphertext to the internal profiles.id
        # (store_birth), not the public profile_no.
        decrypted = crypto.decrypt(
            "birth", "births", "birth_enc", row["profile_id"], row["birth_enc"]
        )
        unit.connection.execute(
            text("""
                INSERT INTO access_log (staff_id, customer_id, accessed_at, action, object_ref)
                VALUES (:staff, :customer, CURRENT_TIMESTAMP, 'customer.birth.full_view', :ref)
            """),
            {
                "staff": user["id"],
                "customer": customer_id,
                "ref": f"{row['orfate_customer_id']}:{row['profile_no']}",
            },
        )
        unit.connection.execute(
            text("""
                INSERT INTO alerts (type, severity, content, status)
                VALUES ('sensitive_birth_view', 'important', :content, 'open')
            """),
            {
                "content": (
                    f"Staff {user['account']} viewed full birth record for "
                    f"{row['orfate_customer_id']} ({row['profile_no']})."
                )
            },
        )
    return JSONResponse(
        {
            "orfate_customer_id": row["orfate_customer_id"],
            "profile_no": row["profile_no"],
            "birth": decrypted.get("birth"),
        },
        headers={"Cache-Control": "no-store"},
    )


@router.post("/{customer_id:int}/delete", dependencies=WRITE)
def delete_customer(
    customer_id: int,
    body: ConfirmedAction,
    request: Request,
    auth: Auth,
    user: Staff,
):
    grants = access(auth, user, "customers", write=True)
    if "action.customer.delete" not in grants:
        raise ApiError("forbidden")
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "customer.delete", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "customers", extra=("action.customer.delete",))
        cust = (
            unit.connection.execute(
                text(
                    "SELECT orfate_customer_id FROM customers WHERE id = :cid AND deleted_at IS NULL"
                ),
                {"cid": customer_id},
            )
            .mappings()
            .one_or_none()
        )
        if cust is None:
            raise ApiError("not_found")
        retained = unit.connection.execute(
            text(
                "SELECT public.delete_customer_account(:cid, 'staff', :staff, :reason)"
            ),
            {"cid": customer_id, "staff": user["id"], "reason": body.reason.strip()},
        ).scalar_one()
        unit.trace_objects.append(("customers", customer_id, None, None))
        if retained < 0:
            raise ApiError("not_found")
        unit.connection.execute(
            text("""
                INSERT INTO alerts (type, severity, content, status)
                VALUES ('sensitive_customer_delete', 'important', :content, 'open')
            """),
            {
                "content": (
                    f"Staff {user['account']} deleted customer data for "
                    f"{cust['orfate_customer_id']} (retained_orders={retained})."
                )
            },
        )
    return {"deleted": True, "orders_retained_anonymized": int(retained)}
