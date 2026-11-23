from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.orders import holdings
from app.pieces.photos import RETAINED_PHOTOS, read_piece_photo
from app.storefront.accounts import connect, lock_customer
from app.storefront.bag import Customer
from app.storefront.reading_inputs import now_utc
from app.storefront.readings import client_scope, limit_queries, response
from app.storefront.verification import MEDIA_HEADERS, VerifyInput, checked_match

router = APIRouter(prefix="/proxy/v1/holdings")
Id = Annotated[int, Path(gt=0)]
PAGE = Annotated[int, Query(ge=1, le=1000)]
PIECE_PHOTO = (
    RETAINED_PHOTOS + " AND ph.piece_id=h.piece_id AND ph.shipment_id=h.shipment_id "
)
HELD = """
    FROM holdings h JOIN pieces p ON p.id=h.piece_id AND p.deleted_at IS NULL
    JOIN products pr ON pr.id=p.product_id
    LEFT JOIN shopify_mirror_products m ON m.shopify_id=pr.shopify_product_id
    LEFT JOIN holding_claim_notices n ON n.holding_id=h.id
    LEFT JOIN profiles giver ON giver.id=h.giver_profile_id AND giver.owner_customer_id=h.owner_customer_id
          AND giver.deleted_at IS NULL
    WHERE h.owner_customer_id=%s AND h.ended_at IS NULL AND h.deleted_at IS NULL
"""
GIFTS = """
    SELECT i.id,o.order_no,i.paid_minor,i.unit_price_minor,o.currency,
        COALESCE(m.payload->>'title',p.product_code,'Piece') AS title,friend.profile_no AS profile_id,
        COALESCE(friend.remark,friend.subject_name) AS recipient,
        (o.status_times->>'delivered')::timestamptz AS delivered_at
    FROM orders o JOIN order_items i ON i.order_id=o.id
    LEFT JOIN variants v ON v.id=i.variant_id LEFT JOIN products p ON p.id=v.product_id
    LEFT JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
    LEFT JOIN profiles friend ON friend.id=i.for_profile_id AND friend.owner_customer_id=o.customer_id AND friend.deleted_at IS NULL
    WHERE o.customer_id=%s AND o.status='delivered' AND o.deleted_at IS NULL AND i.deleted_at IS NULL
      AND i.is_gift AND i.buyer_gift_hidden_at IS NULL
"""


class GiverInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    giver_note: str | None = Field(default=None, max_length=120)
    giver_profile: str | None = Field(default=None, max_length=70)


def session(request, identity):
    if not holdings.enabled():
        raise ApiError("service_paused")
    now = now_utc()
    crypto = configured_crypto()
    limit_queries(crypto, client_scope(request, identity, crypto), now)
    return crypto, now


def owner(db, identity):
    return lock_customer(db, identity)["id"]


def held_items(db, crypto, customer, limit, offset=0):
    rows = db.execute(
        """
        SELECT h.id,h.source,h.started_at,h.giver_note,h.giver_note_enc,giver.profile_no AS giver_profile,
               n.created_at IS NOT NULL AS claim_notice,p.piece_no,
               COALESCE(m.payload->>'title',pr.product_code) AS title,
               (SELECT ph.id """
        + PIECE_PHOTO
        + """
                  ORDER BY ph.taken_at DESC,ph.id DESC LIMIT 1) AS photo_id
        """
        + HELD
        + " ORDER BY n.created_at DESC NULLS LAST,h.started_at DESC,h.id DESC LIMIT %s OFFSET %s",
        (customer, limit, offset),
    ).fetchall()
    for row in rows:
        encrypted = row.pop("giver_note_enc")
        if encrypted is not None:
            row["giver_note"] = crypto.decrypt(
                "holding", "holdings", "giver_note_enc", row["id"], encrypted
            )
        row["started_at"] = row["started_at"].isoformat()
    return rows


def gift_items(db, customer, page=None):
    if page is None:
        rows = db.execute(
            "SELECT * FROM (SELECT q.*, row_number() OVER (PARTITION BY q.profile_id ORDER BY delivered_at DESC NULLS LAST,id DESC) AS rank FROM ("
            + GIFTS
            + ") q WHERE q.profile_id IS NOT NULL) ranked WHERE rank<=3 ORDER BY rank,id DESC",
            (customer,),
        ).fetchall()
    else:
        rows = db.execute(
            GIFTS
            + " ORDER BY delivered_at DESC NULLS LAST,i.id DESC LIMIT 21 OFFSET %s",
            (customer, (page - 1) * 20),
        ).fetchall()
    for row in rows:
        date = row["delivered_at"]
        row["delivered_at"] = date.isoformat() if date else None
        row.pop("rank", None)
    return rows


@router.get("")
def list_holdings(request: Request, identity: Customer, page: PAGE = 1):
    crypto, _ = session(request, identity)
    with connect() as db:
        customer = owner(db, identity)
        rows = held_items(db, crypto, customer, 21, (page - 1) * 20)
        givers = db.execute(
            """
            SELECT profile_no AS id,COALESCE(remark,subject_name,'Shared profile') AS name
            FROM profiles WHERE owner_customer_id=%s AND source='shared' AND deleted_at IS NULL ORDER BY id LIMIT 10
            """,
            (customer,),
        ).fetchall()
    return response(
        {
            "items": rows[:20],
            "givers": givers,
            "next_page": page + 1 if len(rows) > 20 else None,
        }
    )


@router.get("/home")
def home(request: Request, identity: Customer):
    crypto, _ = session(request, identity)
    with connect() as db:
        customer = owner(db, identity)
        return response(
            {
                "items": held_items(db, crypto, customer, 4),
                "gifts": gift_items(db, customer),
            }
        )


@router.get("/gifts")
def gifts(request: Request, identity: Customer, page: PAGE = 1):
    session(request, identity)
    with connect() as db:
        rows = gift_items(db, owner(db, identity), page)
    return response(
        {"items": rows[:20], "next_page": page + 1 if len(rows) > 20 else None}
    )


@router.delete("/gifts/{item}")
def hide_gift(request: Request, identity: Customer, item: Id):
    _, now = session(request, identity)
    with connect() as db:
        customer = owner(db, identity)
        row = db.execute(
            """
            UPDATE order_items i SET buyer_gift_hidden_at=COALESCE(i.buyer_gift_hidden_at,%s),
                updated_at=CASE WHEN i.buyer_gift_hidden_at IS NULL THEN %s ELSE i.updated_at END,
                version=i.version+(i.buyer_gift_hidden_at IS NULL)::int
            FROM orders o WHERE i.id=%s AND i.order_id=o.id AND o.customer_id=%s AND o.status='delivered'
              AND i.is_gift AND i.deleted_at IS NULL AND o.deleted_at IS NULL
            """,
            (now, now, item, customer),
        )
        if not row.rowcount:
            raise ApiError("not_found")
    return response({"hidden": True})


@router.post("/claim")
def claim(request: Request, identity: Customer, body: VerifyInput):
    _, now = session(request, identity)
    _key, valid = checked_match(request, body)
    piece = valid["piece_id"]
    with connect() as db:
        customer = owner(db, identity)
        holdings.lock_piece(db, piece)
        card = db.execute(
            """
            SELECT c.shipment_id,EXISTS (
                SELECT 1 FROM shipments s JOIN order_items i ON i.order_id=s.order_id
                WHERE s.id=c.shipment_id AND i.piece_id=p.id AND i.is_gift AND i.deleted_at IS NULL
            ) AS gifted
            FROM pieces p JOIN piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id
            WHERE p.id=%s AND c.id=%s AND c.status='active' AND c.deleted_at IS NULL
            """,
            (piece, valid["card_id"]),
        ).fetchone()
        if not card:
            raise ApiError("verify_failed")
        result = holdings.add_holding(
            db,
            customer,
            piece,
            card["shipment_id"],
            "gift" if card["gifted"] else "card",
            now,
            notify=True,
        )
    if result == "already_held":
        raise ApiError("already_held")
    return response({"status": result})


@router.patch("/{record}")
def update(request: Request, identity: Customer, record: Id, body: GiverInput):
    crypto, now = session(request, identity)
    change_note = "giver_note" in body.model_fields_set
    change_giver = "giver_profile" in body.model_fields_set
    if not change_note and not change_giver:
        raise ApiError("validation_failed")
    with connect() as db:
        customer = owner(db, identity)
        profile = None
        if body.giver_profile:
            entry = db.execute(
                "SELECT id FROM profiles WHERE profile_no=%s AND source='shared' AND owner_customer_id=%s AND deleted_at IS NULL",
                (body.giver_profile, customer),
            ).fetchone()
            if not entry:
                raise ApiError("not_found")
            profile = entry["id"]
        note = (
            crypto.encrypt(
                "holding", "holdings", "giver_note_enc", record, body.giver_note
            )
            if body.giver_note
            else None
        )
        changed = db.execute(
            """
            UPDATE holdings SET giver_note=CASE WHEN %s THEN NULL ELSE giver_note END,
                giver_note_enc=CASE WHEN %s THEN %s ELSE giver_note_enc END,
                giver_profile_id=CASE WHEN %s THEN %s ELSE giver_profile_id END,
                updated_at=%s,version=version+1
            WHERE id=%s AND owner_customer_id=%s AND deleted_at IS NULL AND ended_at IS NULL AND source<>'purchase'
            """,
            (
                change_note,
                change_note,
                note,
                change_giver,
                profile,
                now,
                record,
                customer,
            ),
        ).rowcount
        if not changed:
            raise ApiError("not_found")
    return response({"updated": True})


@router.delete("/{record}")
def remove(request: Request, identity: Customer, record: Id):
    _, now = session(request, identity)
    with connect() as db:
        holdings.remove_holding(db, owner(db, identity), record, now)
    return response({"released": True})


@router.get("/{record}/photos/{photo}")
def photo(request: Request, identity: Customer, record: Id, photo: Id):
    session(request, identity)
    with connect() as db:
        customer = owner(db, identity)
        row = db.execute(
            "SELECT m.object_path,m.checksum "
            + RETAINED_PHOTOS
            + """
            AND ph.id=%s AND EXISTS (
                SELECT 1 FROM holdings h WHERE h.owner_customer_id=%s AND h.id=%s
                  AND h.ended_at IS NULL AND h.deleted_at IS NULL
                  AND h.piece_id=ph.piece_id AND h.shipment_id=ph.shipment_id
            )
            """,
            (photo, customer, record),
        ).fetchone()
    if not row:
        raise ApiError("not_found")
    return Response(
        read_piece_photo(row["object_path"], row["checksum"]),
        media_type="image/jpeg",
        headers=MEDIA_HEADERS,
    )
