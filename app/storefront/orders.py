import os
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from redis.exceptions import RedisError

from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.orders import holdings
from app.orders.lifecycle import cancel_order, enabled, managed_order
from app.pieces.photos import read_piece_photo
from app.storefront.accounts import KEY, connect, lock_customer
from app.storefront.bag import Customer
from app.storefront.checkout_inputs import CheckoutEmail
from app.storefront.order_views import (
    claim_local_orders,
    order_card,
    order_detail,
    order_photo,
    order_summary,
    owned_order,
)
from app.storefront.reading_inputs import now_utc
from app.storefront.readings import (
    Identity,
    client_scope,
    limit_queries,
    rate_cache,
    response,
)
from app.storefront.receipts import once
from app.storefront.verify_limits import WINDOW, remote_address

router = APIRouter(prefix="/proxy/v1/orders")
ORDER_PATTERN = r"^OF-[A-F0-9]{32}$"
OrderNo = Annotated[str, Path(pattern=ORDER_PATTERN)]


class OrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class LookupInput(OrderInput):
    order_no: Annotated[str, Field(max_length=35, pattern=ORDER_PATTERN)]
    email: CheckoutEmail


class CancelInput(OrderInput):
    confirmed_fee_minor: Annotated[int, Field(ge=0)] | None = None


class HoldingInput(OrderInput):
    include_when_delivered: bool


def ready(request, identity):
    if not enabled():
        raise ApiError("service_paused")
    crypto = configured_crypto()
    now = now_utc()
    limit_queries(crypto, client_scope(request, identity, crypto), now)
    return crypto, now


def account(db, crypto, identity, now):
    owner = lock_customer(db, identity)["id"]
    claim_local_orders(db, identity, owner, now, crypto=crypto)
    return owner


@router.get("")
def orders(
    request: Request, identity: Customer, page: Annotated[int, Query(ge=1, le=1000)] = 1
):
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        rows = db.execute(
            """
            SELECT * FROM orders WHERE customer_id=%s AND deleted_at IS NULL
            ORDER BY created_at DESC,id DESC LIMIT 21 OFFSET %s
            """,
            (owner, (page - 1) * 20),
        ).fetchall()
        return response(
            {
                "orders": [order_summary(row) for row in rows[:20]],
                "next_page": page + 1 if len(rows) > 20 else None,
            }
        )


@router.post("/lookup")
def lookup(request: Request, identity: Identity, body: LookupInput):
    crypto, _now = ready(request, identity)
    url = os.environ["ORFATE_CELERY_BROKER_URL"]
    scope = crypto.digest("order_lookup_ip", remote_address(request)).hex()
    try:
        accepted = rate_cache(url).eval(
            WINDOW, 1, f"orfate:orders:lookup:{scope}", 3600, 5, uuid4().hex
        )
    except RedisError as error:
        raise ApiError("service_paused") from error
    if not accepted:
        raise ApiError("rate_limited")
    email = crypto.digest("checkout_email", body.email.casefold())
    with connect() as db:
        row = db.execute(
            """
            SELECT order_no,status,type,created_at,paid_at,cancelled_at,
                   refund_at,cancellation_reason,subtotal_minor,shipping_minor,discount_minor,
                   tax_minor,total_minor,currency,refund_minor
            FROM orders WHERE order_no=%s AND checkout_email_hash=%s AND deleted_at IS NULL
            """,
            (body.order_no, email),
        ).fetchone()
        if row is None:
            raise ApiError("order_lookup_failed")
        return response(order_summary(row))


@router.get("/{no}")
def detail(request: Request, identity: Customer, no: OrderNo):
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        return response(
            order_detail(db, crypto, owned_order(db, owner, no), owner, now)
        )


@router.post("/{no}/cancel")
def cancel(
    request: Request, identity: Customer, no: OrderNo, key: KEY, body: CancelInput
):
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        order = owned_order(db, owner, no, lock=True)

        def action():
            cancel_order(db, order, owner, now, body.confirmed_fee_minor)
            return order_detail(db, crypto, owned_order(db, owner, no), owner, now)

        value, _ = once(
            db,
            crypto,
            crypto.digest("order_owner", owner),
            key,
            f"POST /orders/{no}/cancel",
            body.model_dump(),
            now,
            action,
        )
        if managed_order(db, order["id"]):
            value = order_detail(db, crypto, owned_order(db, owner, no), owner, now)
        return response(value)


@router.get("/{no}/photos/{photo_id}")
def photo(
    request: Request,
    identity: Customer,
    no: OrderNo,
    photo_id: Annotated[int, Path(gt=0)],
):
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        current = owned_order(db, owner, no)
        record = order_photo(db, current["id"], photo_id)
    if record is None:
        raise ApiError("not_found")
    return Response(
        read_piece_photo(record["object_path"], record["checksum"]),
        media_type="image/jpeg",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/{no}/holding")
def holding(request: Request, identity: Customer, no: OrderNo, body: HoldingInput):
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        order = owned_order(db, owner, no, lock=True)
        view = order_detail(db, crypto, order, owner, now)
        if view["holding"] is None:
            raise ApiError("not_found")
        if order["holding_answer"] != body.include_when_delivered:
            db.execute(
                "UPDATE orders SET holding_answer=%s,updated_at=%s,version=version+1 WHERE id=%s",
                (body.include_when_delivered, now, order["id"]),
            )
        return response({"include_when_delivered": body.include_when_delivered})


@router.get("/{no}/items/{item}/card")
def buyer_card(
    request: Request, identity: Customer, no: OrderNo, item: Annotated[int, Path(gt=0)]
):
    if not holdings.enabled():
        raise ApiError("not_found")
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        current = owned_order(db, owner, no, lock=True)
        card = order_card(db, owner, current["id"], item)
        code = crypto.decrypt(
            "piece_card",
            "piece_cards",
            "code_enc",
            card["code_hash"].hex(),
            card["code_enc"],
        )
    return response({"piece_no": card["piece_no"], "random_code": code})


@router.post("/{no}/items/{item}/holding")
def buyer_holding(
    request: Request, identity: Customer, no: OrderNo, item: Annotated[int, Path(gt=0)]
):
    if not holdings.enabled():
        raise ApiError("not_found")
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        current = owned_order(db, owner, no, lock=True)
        card = order_card(db, owner, current["id"], item)
        result = holdings.add_holding(
            db, owner, card["piece_id"], card["shipment_id"], "purchase", now
        )
        return response({"status": result})
