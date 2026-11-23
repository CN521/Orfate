from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.errors import ApiError
from app.storefront import bag_session as session
from app.storefront import bag_store as store
from app.storefront.accounts import KEY, connect, lock_customer, signed_customer
from app.storefront.bag_inputs import (
    AddItem,
    ChangeItem,
    Code,
    MoveFavorite,
    Profile,
    RemoveLine,
    SaveFavorite,
)
from app.storefront.bag_session import CartToken
from app.storefront.reading_inputs import now_utc
from app.storefront.readings import Identity, client_scope, limit_queries, response
from app.storefront.receipts import once

router = APIRouter(prefix="/proxy/v1")
Customer = Annotated[str, Depends(signed_customer)]


def bag_request(request, identity):
    crypto = session.ready()
    now = now_utc()
    limit_queries(crypto, client_scope(request, identity, crypto), now)
    return crypto, now


def guest_identity(crypto, identity, token, now):
    if not token:
        return None
    try:
        return session.verified(crypto, token, now)
    except ApiError:
        if not identity:
            raise
        return None


def customer_pk(db, identity):
    return lock_customer(db, identity)["id"] if identity else None


@router.post("/cart/session")
def new_cart_session(request: Request, identity: Identity):
    crypto, now = bag_request(request, identity)
    return response({"token": None if identity else session.issue(crypto, now)})


@router.get("/cart")
def read_cart(request: Request, identity: Identity, token: CartToken = None):
    crypto, now = bag_request(request, identity)
    guest = guest_identity(crypto, identity, token, now)
    with connect() as db:
        owner = customer_pk(db, identity)
        bag = store.enter(db, owner, guest, now)
        return response(store.cart_view(db, bag, owner))


def change_cart(request, identity, token, request_key, body, action, *, create=False):
    crypto, now = bag_request(request, identity)
    guest = guest_identity(crypto, identity, token, now)
    if identity is None and guest is None:
        raise ApiError("cart_token_invalid")
    with connect() as db:
        owner = customer_pk(db, identity)
        bag = store.enter(db, owner, guest, now)
        if bag is None and not create:
            raise ApiError("not_found")
        scope = crypto.digest(
            "bag_actor",
            ["account", owner] if owner is not None else ["guest", guest[0].hex()],
        )

        def apply():
            nonlocal bag
            if bag is None:
                bag = store.create_bag(db, owner, guest)
            action(db, bag, owner, now)
            return {"applied": True}

        once(
            db,
            crypto,
            scope,
            request_key,
            f"{request.method} /cart",
            body.model_dump(mode="json", exclude_unset=True),
            now,
            apply,
        )
        return response(store.cart_view(db, bag, owner))


@router.post("/cart")
def add_to_cart(
    request: Request,
    identity: Identity,
    key: KEY,
    body: AddItem,
    token: CartToken = None,
):
    def add(db, bag, owner, now):
        person = store.choose_recipient(db, owner, body.profile_id)
        variant = store.db_variant(db, body.product_code, body.variant_id)
        store.add_units(db, bag, variant, person, body.quantity, now, now)

    return change_cart(request, identity, token, key, body, add, create=True)


@router.patch("/cart")
def update_cart(
    request: Request,
    identity: Identity,
    key: KEY,
    body: ChangeItem,
    token: CartToken = None,
):
    changed = body.model_fields_set
    if (
        not changed.intersection({"quantity", "profile_id"})
        or ("quantity" in changed and body.quantity is None)
        or (
            "move_quantity" in changed
            and (body.move_quantity is None or "profile_id" not in changed)
        )
        or ("quantity" in changed and "move_quantity" in changed)
    ):
        raise ApiError("validation_failed")

    def update(db, bag, owner, now):
        row = store.cart_line(db, bag, body.id)
        person = (
            store.choose_recipient(db, owner, body.profile_id)
            if "profile_id" in changed
            else row["for_profile_id"]
        )
        quantity = body.quantity or row["quantity"]
        moved = body.move_quantity or quantity
        if moved > quantity:
            raise ApiError("validation_failed", {"fields": ["move_quantity"]})
        store.update_cart_line(db, bag, row, person, quantity, moved, now)

    return change_cart(request, identity, token, key, body, update)


@router.delete("/cart")
def remove_from_cart(
    request: Request,
    identity: Identity,
    key: KEY,
    body: RemoveLine,
    token: CartToken = None,
):
    def remove(db, bag, _owner, now):
        row = store.cart_line(db, bag, body.id)
        store.remove_cart_line(db, row["id"], now)

    return change_cart(request, identity, token, key, body, remove)


@router.get("/wishlist")
def read_wishlist(request: Request, identity: Customer):
    bag_request(request, identity)
    with connect() as db:
        return response(store.wishlist_view(db, customer_pk(db, identity)))


@router.get("/wishlist/status")
def wishlist_status(
    request: Request,
    identity: Customer,
    product_code: Code,
    profile_id: Profile | None = None,
):
    bag_request(request, identity)
    with connect() as db:
        owner = customer_pk(db, identity)
        person = store.choose_recipient(db, owner, profile_id)
        product = store.db_product(db, product_code)
        return response({"saved": store.saved(db, owner, product, person) is not None})


def change_wishlist(request, identity, key, body, action):
    crypto, now = bag_request(request, identity)
    with connect() as db:
        owner = customer_pk(db, identity)
        scope = crypto.digest("wishlist_actor", owner)
        result, _ = once(
            db,
            crypto,
            scope,
            key,
            f"{request.method} /wishlist",
            body.model_dump(mode="json", exclude_unset=True),
            now,
            lambda: action(db, owner, now),
        )
    return response(result)


@router.put("/wishlist")
def set_wishlist(request: Request, identity: Customer, key: KEY, body: SaveFavorite):
    def set_item(db, owner, now):
        person = store.choose_recipient(db, owner, body.profile_id)
        product = store.db_product(db, body.product_code)
        store.set_saved(db, owner, product, person, body.saved, now)
        return {"saved": body.saved}

    return change_wishlist(request, identity, key, body, set_item)


@router.patch("/wishlist")
def update_wishlist(request: Request, identity: Customer, key: KEY, body: MoveFavorite):
    def move(db, owner, now):
        row = store.wishlist_entry(db, owner, body.id)
        person = store.choose_recipient(db, owner, body.profile_id)
        store.move_wishlist_entry(db, owner, row, person, now)
        return store.wishlist_view(db, owner)

    return change_wishlist(request, identity, key, body, move)


@router.delete("/wishlist")
def delete_wishlist(request: Request, identity: Customer, key: KEY, body: RemoveLine):
    def remove(db, owner, now):
        row = store.wishlist_entry(db, owner, body.id)
        store.remove_wishlist_entry(db, row["id"], now)
        return store.wishlist_view(db, owner)

    return change_wishlist(request, identity, key, body, remove)
