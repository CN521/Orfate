from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.admin.procurement_routes import access, verify_operator
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin.runtime import database_engine
from app.admin.workspace import allowed, write_access
from app.core.errors import ApiError
from app.core.service import Actor, WriteConflict
from app.orders.holdings import enabled as holdings_enabled
from app.pieces.numbering import Numbering, get_numbering
from app.pieces.photos import read_piece_photo
from app.pieces.service import customer_service

router = APIRouter(prefix="/admin/v1/pieces")

PIECES = """
    SELECT p.id,p.version,p.piece_no,p.status,p.created_at,b.batch_no,pr.product_code
    FROM pieces p JOIN product_batches b ON b.id=p.product_batch_id
    JOIN products pr ON pr.id=p.product_id WHERE p.deleted_at IS NULL
"""
PHOTOS = """
    FROM piece_photos f JOIN media_files m ON m.id=f.file_id JOIN pieces p ON p.id=f.piece_id
    WHERE f.piece_id=%s AND f.deleted_at IS NULL AND p.deleted_at IS NULL AND m.deleted_at IS NULL
      AND m.type='piece_photo' AND m.visibility='private' AND m.record_type='piece' AND m.record_id=p.id
"""


class NumberingChange(ConfirmedAction, Numbering):
    version: int = Field(gt=0)


class CardService(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    order_no: str = Field(pattern=r"^OF-[A-F0-9]{32}$")
    version: int = Field(gt=0)
    action: Literal["reissue", "return", "exchange", "repair"]
    reason: str = Field(min_length=1, max_length=240)
    resellable: bool = False


def super_admin(user):
    if user["level"] != "super_admin":
        raise ApiError("forbidden")


@router.get("")
def listing(
    auth: Auth,
    user: Staff,
    before: int | None = None,
    search: Annotated[str, Query(max_length=120)] = "",
):
    access(auth, user, "pieces")
    with auth.connect() as connection:
        rows = connection.execute(
            PIECES
            + """
            AND p.id<%s AND position(upper(%s) IN upper(p.piece_no))>0
            ORDER BY p.id DESC LIMIT 51
        """,
            (before if before is not None else 2**63 - 1, search.strip()),
        ).fetchall()
    return {
        "items": rows[:50],
        "before": rows[49]["id"] if len(rows) > 50 else None,
        "can_configure": user["level"] == "super_admin",
    }


@router.get("/numbering")
def numbering(auth: Auth, user: Staff):
    super_admin(user)
    with database_engine(auth.config.database_url).connect() as connection:
        row, config = get_numbering(connection)
    return config.model_dump() | {"version": row["version"]}


@router.post("/numbering", dependencies=WRITE)
def change_numbering(body: NumberingChange, request: Request, auth: Auth, user: Staff):
    super_admin(user)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "pieces.numbering", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "pieces")
        row, _ = get_numbering(unit.connection)
        if row["version"] != body.version:
            raise ApiError(
                "operation_conflict", {"message": "编号设置已变更，请刷新。"}
            )
        values = body.model_dump(include=set(Numbering.model_fields))
        try:
            changed = unit.change(
                service.tables["settings"],
                row["id"],
                body.version,
                {"value": values, "modified_by": user["id"], "modified_at": unit.now},
            )
        except WriteConflict as error:
            raise ApiError(
                "operation_conflict", {"message": "编号设置已变更，请刷新。"}
            ) from error
    return {"version": changed["version"]}


@router.get("/{piece_id:int}")
def detail(piece_id: int, auth: Auth, user: Staff):
    grants = access(auth, user, "pieces")
    with auth.connect() as connection:
        piece = connection.execute(PIECES + " AND p.id=%s", (piece_id,)).fetchone()
        if not piece:
            raise ApiError("not_found")
        photos = connection.execute(
            "SELECT f.id,f.taken_at " + PHOTOS + " ORDER BY f.id DESC LIMIT 100",
            (piece_id,),
        ).fetchall()
        history = connection.execute(
            """
            SELECT occurred_at,old_value,new_value,reason FROM admin_change_audit
            WHERE table_name='pieces' AND record_id=%s AND field_name='status'
            ORDER BY id DESC LIMIT 100
        """,
            (piece_id,),
        ).fetchall()
    return piece | {
        "photos": photos,
        "history": history,
        "can_service_card": holdings_enabled()
        and allowed(user, grants, "pieces", write=True)
        and piece["status"] in {"sold", "held", "released"},
    }


@router.post("/{piece_id:int}/card-service", dependencies=WRITE)
def service_card(piece_id: int, body: CardService, auth: Auth, user: Staff):
    if not holdings_enabled():
        raise ApiError("service_paused")
    if body.resellable and body.action not in {"return", "exchange"}:
        raise ApiError("validation_failed")
    with auth.connect() as connection:
        write_access(connection, user, "pieces")
        result = customer_service(connection, piece_id, body, user["id"])
    return {"status": "applied", "issued": result}


@router.get("/{piece_id:int}/photos/{photo_id:int}")
def photo(piece_id: int, photo_id: int, auth: Auth, user: Staff):
    access(auth, user, "pieces")
    with auth.connect() as connection:
        row = connection.execute(
            "SELECT m.object_path,m.checksum " + PHOTOS + " AND f.id=%s",
            (piece_id, photo_id),
        ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return Response(
        read_piece_photo(row["object_path"], row["checksum"]), media_type="image/jpeg"
    )
