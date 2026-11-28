import os
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from app.core.errors import ApiError
from app.storefront import bag_store
from app.storefront import checkout_store as store
from app.storefront.accounts import KEY, connect
from app.storefront.bag import bag_request, customer_pk, guest_identity
from app.storefront.bag_session import CartToken
from app.storefront.checkout_inputs import QuoteInput, SubmitInput
from app.storefront.readings import Identity, response
from app.storefront.receipts import once

router = APIRouter(prefix="/proxy/v1/checkout")


def ready(request, identity):
    if os.environ.get("ORFATE_LOCAL_CHECKOUT_ENABLED") != "true":
        raise ApiError("service_paused")
    return bag_request(request, identity)


def actor(db, crypto, identity, guest):
    owner = customer_pk(db, identity)
    if owner is not None:
        return owner, crypto.digest("checkout_actor", ["account", owner])
    if guest is None:
        raise ApiError("cart_token_invalid")
    return None, crypto.digest("checkout_actor", ["guest", guest[0].hex()])


@router.get("/addresses")
def checkout_addresses(request: Request, identity: Identity):
    crypto, _now = ready(request, identity)
    if not identity:
        raise ApiError("login_required")
    with connect() as db:
        owner = customer_pk(db, identity)
        return response({"addresses": store.addresses(db, crypto, owner)})


@router.post("/quote")
def quote(
    request: Request,
    identity: Identity,
    key: KEY,
    body: QuoteInput,
    token: CartToken = None,
):
    crypto, now = ready(request, identity)
    guest = guest_identity(crypto, identity, token, now)
    with connect() as db:
        owner, scope = actor(db, crypto, identity, guest)
        bag = bag_store.enter(db, owner, guest, now)
        result, _ = once(
            db,
            crypto,
            scope,
            key,
            "POST /checkout/quote",
            body.model_dump(mode="json"),
            now,
            lambda: store.make_quote(db, crypto, scope, bag, owner, body, now),
        )
        if datetime.fromisoformat(result["expires_at"]) <= now:
            raise ApiError("quote_expired")
        return response(result)


@router.post("")
def checkout(
    request: Request,
    identity: Identity,
    key: KEY,
    body: SubmitInput,
    token: CartToken = None,
):
    crypto, now = ready(request, identity)
    if not body.recipients_confirmed:
        raise ApiError("recipients_not_confirmed")
    guest = guest_identity(crypto, identity, token, now)
    with connect() as db:
        owner, scope = actor(db, crypto, identity, guest)
        bag = bag_store.enter(db, owner, guest, now)
        once(
            db,
            crypto,
            scope,
            key,
            "POST /checkout",
            body.model_dump(mode="json"),
            now,
            lambda: store.place_order(
                db, crypto, scope, bag, owner, identity, body.quote_id, now
            ),
        )
        result = store.payment_result(
            db, crypto, scope, body.quote_id, now, quote_id=True, owner=owner
        )
        if result.get("payment_state") == "preparing":
            return JSONResponse(
                result, status_code=202, headers={"Cache-Control": "no-store"}
            )
        return response(result)


@router.get("/payment")
def payment_status(
    request: Request, identity: Identity, quote_id: UUID, token: CartToken = None
):
    crypto, now = ready(request, identity)
    guest = guest_identity(crypto, identity, token, now)
    with connect() as db:
        owner, scope = actor(db, crypto, identity, guest)
        return response(
            store.payment_result(
                db, crypto, scope, quote_id, now, quote_id=True, owner=owner
            )
        )


@router.get("/preview")
def payment_preview(
    request: Request,
    identity: Identity,
    order: Annotated[str, Query(pattern=r"^OF-[A-F0-9]{32}$")],
    token: CartToken = None,
):
    crypto, now = ready(request, identity)
    guest = guest_identity(crypto, identity, token, now)
    with connect() as db:
        owner, scope = actor(db, crypto, identity, guest)
        return response(
            store.payment_result(
                db, crypto, scope, order, now, owner=owner, preview=True
            )
        )
