import os
from contextlib import contextmanager
from typing import Annotated

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.admin import workspace
from app.admin.routes import WRITE, Auth, Staff
from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.core.trace import append_event
from app.orders import packing
from app.pieces.numbering import PieceNumber
from app.pieces.photos import RETAINED_PHOTOS, read_piece_photo
from app.shopify import fulfillment_intents

router = APIRouter(prefix="/admin/v1/shipping")
OrderNo = Annotated[str, Path(pattern=r"^OF-[A-F0-9]{32}$")]


class ShippingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class PickInput(ShippingInput):
    piece_no: PieceNumber


class BindInput(PickInput):
    random_code: str = Field(min_length=1, max_length=400)


class CardInput(ShippingInput):
    count: int = Field(ge=1, le=40)


class DispatchInput(ShippingInput):
    carrier: Annotated[
        str, StringConstraints(min_length=1, max_length=80, pattern=r"^[^\p{Cc}]+$")
    ]
    tracking: str = Field(
        min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._/-]*$"
    )
    evidence_ref: str | None = Field(
        default=None, max_length=200, pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]*$"
    )


def enabled():
    return os.environ.get("ORFATE_LOCAL_SHIPPING_ENABLED") == "true"


@contextmanager
def session(auth, user, *, write=False):
    if not enabled():
        raise ApiError("service_paused")
    with auth.connect() as db:
        grants = (
            workspace.write_access(db, user, "orders")
            if write
            else workspace.permissions(db, user)
        )
        if not workspace.allowed(user, grants, "orders"):
            raise ApiError("forbidden")
        yield db, grants


def view(db, current, grants, user):
    staged = packing.shipment(db, current["id"])
    fulfillment = fulfillment_intents.record(db, current["id"])
    items = db.execute(
        """
        SELECT i.id,COALESCE(m.payload->>'title',pr.product_code) AS title,
               v.sku,i.is_gift,p.piece_no,COALESCE(c.status='active',false) AS card_bound,
               CASE WHEN r.is_self THEN '本人' ELSE COALESCE(r.remark,r.subject_name) END AS recipient,
               COALESCE(photo.ids,ARRAY[]::bigint[]) AS photo_ids
        FROM order_items i JOIN variants v ON v.id=i.variant_id
        JOIN products pr ON pr.id=v.product_id
        LEFT JOIN shopify_mirror_products m ON m.shopify_id=pr.shopify_product_id
        LEFT JOIN profiles r ON r.id=i.for_profile_id AND r.owner_customer_id=%s AND r.deleted_at IS NULL
        LEFT JOIN shipment_picks x ON x.order_item_id=i.id AND x.shipment_id=%s
        LEFT JOIN pieces p ON p.id=COALESCE(i.piece_id,x.piece_id) AND p.deleted_at IS NULL
        LEFT JOIN piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id
            AND c.shipment_id=%s AND c.deleted_at IS NULL
        LEFT JOIN LATERAL (
            SELECT array_agg(f.id ORDER BY f.taken_at DESC,f.id DESC) AS ids
            FROM (
                SELECT ph.id,ph.taken_at
        """
        + RETAINED_PHOTOS
        + """
                  AND ph.piece_id=p.id AND ph.shipment_id IS NOT DISTINCT FROM
                      CASE WHEN i.piece_id IS NULL THEN NULL ELSE %s::bigint END
                ORDER BY ph.taken_at DESC,ph.id DESC LIMIT 20
            ) f
        ) photo ON true
        WHERE i.order_id=%s AND i.deleted_at IS NULL ORDER BY i.id
        """,
        (
            current["customer_id"],
            staged["id"] if staged else None,
            staged["id"] if staged else None,
            staged["id"] if staged else None,
            current["id"],
        ),
    ).fetchall()
    result = {
        "order_no": current["order_no"],
        "group_no": current["group_no"],
        "status": current["status"],
        "no_price_slip": current["no_price_slip"],
        "items": items,
        "packing_started": staged is not None,
        "can_write": not current["paid_cancel_pending"]
        and fulfillment is None
        and workspace.allowed(user, grants, "orders", write=True),
        "cancellation_pending": current["paid_cancel_pending"],
        "carrier": staged["carrier"] if staged else None,
        "tracking": staged["tracking_no"] if staged else None,
        "fulfillment_id": staged["shopify_fulfillment_id"] if staged else None,
        "shipped_at": staged["shipped_at"] if staged else None,
    }
    if fulfillment:
        result["dispatch_state"] = fulfillment["state"]
        if fulfillment["state"] != "confirmed":
            result["carrier"] = fulfillment["request"]["carrier"]
            result["tracking"] = fulfillment["request"]["tracking"]
    if "field.contact" in grants and current["shipping_address_enc"]:
        crypto = configured_crypto()
        result["shipping_address"] = crypto.decrypt(
            "checkout",
            "orders",
            "shipping_address_enc",
            current["order_no"],
            current["shipping_address_enc"],
        )
        if current["checkout_email_enc"]:
            result["email"] = crypto.decrypt(
                "checkout",
                "orders",
                "checkout_email_enc",
                current["order_no"],
                current["checkout_email_enc"],
            )
        db.execute(
            "INSERT INTO access_log(staff_id,accessed_at,action,object_ref) VALUES (%s,now(),'shipping.contact',%s)",
            (user["id"], current["order_no"]),
        )
        append_event(
            db,
            "staff",
            user["id"],
            "shipping.contact",
            objects=[("orders", current["id"], None, None)],
        )
    return result


@router.get("")
def list_shipments(
    auth: Auth, user: Staff, before: Annotated[int, Query(gt=0)] = 2**63 - 1
):
    with session(auth, user) as (db, grants):
        items = db.execute(
            """
            SELECT o.id,o.order_no,o.group_no,o.status,o.no_price_slip,s.id IS NOT NULL AS packing_started
            FROM orders o LEFT JOIN shipments s ON s.order_id=o.id AND s.local_packing AND s.deleted_at IS NULL
            WHERE o.local_checkout AND o.type='normal' AND o.deleted_at IS NULL AND o.id<%s
              AND o.status IN ('paid','shipped','in_transit','delivered')
            ORDER BY o.id DESC LIMIT 51
            """,
            (before,),
        ).fetchall()
        return {
            "orders": items[:50],
            "before": items[49]["id"] if len(items) > 50 else None,
            "can_write": workspace.allowed(user, grants, "orders", write=True),
        }


@router.post("/cards", dependencies=WRITE)
def issue_cards(body: CardInput, auth: Auth, user: Staff):
    with session(auth, user, write=True) as (db, _grants):
        cards = packing.stock_cards(db, body.count, user["id"])
        packing.audit(db, user["id"], "cards", [])
        return {"cards": cards}


@router.get("/{no}")
def load(no: OrderNo, auth: Auth, user: Staff):
    with session(auth, user) as (db, grants):
        return view(db, packing.order(db, no), grants, user)


@router.post("/{no}/begin", dependencies=WRITE)
def begin(no: OrderNo, auth: Auth, user: Staff):
    with session(auth, user, write=True) as (db, grants):
        current = packing.order(db, no, lock=True)
        packing.begin(db, current, user["id"])
        return view(db, current, grants, user)


@router.post("/{no}/pick", dependencies=WRITE)
def pick(no: OrderNo, body: PickInput, auth: Auth, user: Staff):
    with session(auth, user, write=True) as (db, grants):
        current = packing.order(db, no, lock=True)
        packing.pick(db, current, body.piece_no, user["id"])
        return view(db, current, grants, user)


@router.post("/{no}/bind", dependencies=WRITE)
def bind(no: OrderNo, body: BindInput, auth: Auth, user: Staff):
    with session(auth, user, write=True) as (db, grants):
        current = packing.order(db, no, lock=True)
        packing.bind(db, current, body.piece_no, body.random_code, user["id"])
        return view(db, current, grants, user)


@router.post("/{no}/remove", dependencies=WRITE)
def remove(no: OrderNo, body: PickInput, auth: Auth, user: Staff):
    with session(auth, user, write=True) as (db, grants):
        current = packing.order(db, no, lock=True)
        packing.remove_pick(db, current, body.piece_no, user["id"])
        return view(db, current, grants, user)


@router.post("/{no}/dispatch", dependencies=WRITE)
def dispatch(no: OrderNo, body: DispatchInput, auth: Auth, user: Staff):
    with session(auth, user, write=True) as (db, grants):
        current = packing.order(db, no, lock=True)
        packing.ship(
            db,
            current,
            user["id"],
            body.carrier,
            body.tracking,
            body.evidence_ref,
            auth.clock(),
        )
        return view(db, packing.order(db, no), grants, user)


@router.get("/{no}/photos/{photo_id:int}")
def packing_photo(no: OrderNo, photo_id: int, auth: Auth, user: Staff):
    with session(auth, user) as (db, _grants):
        current = packing.order(db, no)
        staged = packing.shipment(db, current["id"])
        if not staged:
            raise ApiError("not_found")
        row = db.execute(
            "SELECT m.object_path,m.checksum "
            + RETAINED_PHOTOS
            + """
            AND ph.id=%s AND (
                (ph.shipment_id=%s AND EXISTS (
                    SELECT 1 FROM order_items i WHERE i.order_id=%s AND i.piece_id=ph.piece_id AND i.deleted_at IS NULL
                ))
                OR (ph.shipment_id IS NULL AND EXISTS (
                    SELECT 1 FROM shipment_picks x WHERE x.shipment_id=%s AND x.piece_id=ph.piece_id
                ))
            )
            """,
            (photo_id, staged["id"], current["id"], staged["id"]),
        ).fetchone()
    if not row:
        raise ApiError("not_found")
    return Response(
        read_piece_photo(row["object_path"], row["checksum"]), media_type="image/jpeg"
    )
