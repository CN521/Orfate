from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.admin import workspace
from app.admin.routes import WRITE, Auth, Staff
from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.orders import aftersale_media as media
from app.orders import aftersales
from app.orders.aftersale_inputs import CaseNo, Cursor, Decision, Ticket
from app.orders.aftersale_workflow import process

router = APIRouter(prefix="/admin/v1/aftersales")


@contextmanager
def session(auth, user, *, write=False):
    if not aftersales.enabled():
        raise ApiError("service_paused")
    with auth.connect() as db:
        grants = (
            workspace.write_access(db, user, "aftersales")
            if write
            else workspace.permissions(db, user)
        )
        if not workspace.allowed(user, grants, "aftersales"):
            raise ApiError("forbidden")
        yield db, workspace.allowed(user, grants, "aftersales", write=True)


@router.get("")
def listing(
    auth: Auth,
    user: Staff,
    before: Cursor = None,
    status: Annotated[str | None, Query(max_length=24)] = None,
):
    with session(auth, user) as (db, can_write):
        return aftersales.list_cases(db, before=before, status=status) | {
            "can_write": can_write
        }


@router.get("/materials")
def materials(auth: Auth, user: Staff, q: Annotated[str, Query(max_length=60)] = ""):
    with session(auth, user) as (db, _):
        rows = db.execute(
            """
            SELECT b.id,c.component_no,m.unit FROM material_batches b
            JOIN materials m ON m.id=b.material_id AND m.deleted_at IS NULL
            JOIN components c ON c.id=m.component_id AND c.deleted_at IS NULL
            WHERE b.deleted_at IS NULL AND (%s='' OR b.id::text=%s OR starts_with(lower(c.component_no),lower(%s)))
            ORDER BY b.id DESC LIMIT 30
            """,
            (q, q, q),
        ).fetchall()
        return {"items": rows}


@router.get("/evidence")
def attachment(request: Request, auth: Auth, user: Staff, ticket: Ticket):
    with session(auth, user) as (db, _):
        mime, raw = media.read(
            db, configured_crypto(), ticket, user["id"], "staff", auth.clock()
        )
    return media.reply(mime, raw, request.headers.get("range"))


def view(db, auth, user, can_write, row, crypto):
    return aftersales.view(db, crypto, row, user["id"], "staff", auth.clock()) | {
        "can_write": can_write
    }


@router.get("/{no}")
def detail(no: CaseNo, auth: Auth, user: Staff):
    with session(auth, user) as (db, can_write):
        return view(
            db, auth, user, can_write, aftersales.record(db, no), configured_crypto()
        )


@router.post("/{no}/decisions", dependencies=WRITE)
def decide(no: CaseNo, body: Decision, auth: Auth, user: Staff):
    with session(auth, user, write=True) as (db, can_write):
        crypto = configured_crypto()
        process(
            db,
            crypto,
            aftersales.record(db, no, lock=True),
            user["id"],
            body,
            auth.clock(),
        )
        return view(db, auth, user, can_write, aftersales.record(db, no), crypto)
