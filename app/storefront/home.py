from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from psycopg.types.json import Jsonb

from app.algorithms.engine_adapter import reading
from app.core.errors import ApiError
from app.outreach import config as outreach_config
from app.outreach import consents, current
from app.storefront import home_store as store
from app.storefront import readings_store as readings
from app.storefront.accounts import KEY, connect, signed_customer
from app.storefront.home_inputs import (
    AddressInput,
    Empty,
    GroupChanges,
    GroupCreate,
    NotificationChanges,
    PreferencesChanges,
    ProfileChanges,
)
from app.storefront.reading_inputs import now_utc
from app.storefront.readings import client_scope, limit_queries, ready, response, write

router = APIRouter(prefix="/proxy/v1")
Customer = Annotated[str, Depends(signed_customer)]


def read(request, customer, action):
    crypto = ready()
    now = now_utc()
    limit_queries(crypto, client_scope(request, customer, crypto), now)
    with connect() as connection:
        return response(
            action(connection, crypto, readings.owner(connection, customer), now)
        )


def change(request, customer, key, payload, action):
    return write(
        request,
        customer,
        key,
        f"{request.method} {request.url.path}",
        payload.model_dump(mode="json", exclude_unset=True),
        lambda db, crypto, owner, _scope, now: action(db, crypto, owner, now),
        queue_interpretation=False,
    )


@router.get("/profiles")
def profile_list(request: Request, customer: Customer):
    def listing(db, crypto, owner, now):
        if outreach_config.enabled():
            current.refresh_customer(
                db,
                crypto,
                owner,
                now,
                lambda birth, at: request.app.state.algorithm_pool.run(
                    reading, birth, at
                ),
            )
        return {
            "profiles": store.profile_views(db, crypto, owner, now),
            "groups": [store.group_view(item) for item in store.groups(db, owner)],
            "recycle_bin": store.recycle_bin(db, owner, now),
            "limit": store.PROFILE_LIMIT,
        }

    return read(request, customer, listing)


@router.get("/profiles/groups")
def group_list(request: Request, customer: Customer):
    return read(
        request,
        customer,
        lambda db, _crypto, owner, _now: {
            "groups": [store.group_view(item) for item in store.groups(db, owner)],
        },
    )


@router.post("/profiles/groups")
def create_group(request: Request, customer: Customer, key: KEY, body: GroupCreate):
    return change(
        request,
        customer,
        key,
        body,
        lambda db, _crypto, owner, _now: store.group_view(
            store.insert_group(db, owner, body.name)
        ),
    )


@router.patch("/profiles/groups/{group_id}")
def modify_group(
    request: Request, customer: Customer, key: KEY, group_id: UUID, body: GroupChanges
):
    changes = body.model_dump(exclude_unset=True)
    if not changes or None in changes.values():
        raise ApiError("validation_failed")

    def update(db, _crypto, owner, now):
        group = store.owned_group(db, owner, group_id)
        return store.move_group(
            db,
            owner,
            group,
            changes.get("name", group["name"]),
            changes.get("sort_order"),
            now,
        )

    return change(request, customer, key, body, update)


@router.delete("/profiles/groups/{group_id}")
def delete_group(request: Request, customer: Customer, key: KEY, group_id: UUID):
    def delete(db, _crypto, owner, now):
        group = store.owned_group(db, owner, group_id)
        db.execute(
            """
            UPDATE profiles SET group_id=NULL,updated_at=%s,version=version+1
            WHERE owner_customer_id=%s AND group_id=%s
            """,
            (now, owner, group["id"]),
        )
        db.execute(
            "UPDATE profile_groups SET deleted_at=%s,deleted_by=%s,updated_at=%s,version=version+1 WHERE id=%s",
            (now, owner, now, group["id"]),
        )
        return {"deleted": True}

    return change(request, customer, key, Empty(), delete)


@router.get("/profiles/{profile_id}")
def profile_detail(request: Request, customer: Customer, profile_id: str):
    def detail(db, crypto, owner, now):
        results = store.profile_views(db, crypto, owner, now, profile_id)
        if not results:
            raise ApiError("not_found")
        return results[0]

    return read(request, customer, detail)


@router.patch("/profiles/{profile_id}")
def modify_profile(
    request: Request,
    customer: Customer,
    key: KEY,
    profile_id: str,
    body: ProfileChanges,
):
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise ApiError("validation_failed")

    def update(db, crypto, owner, now):
        profile = store.active_profile(db, owner, profile_id)
        if profile["is_self"]:
            raise ApiError("forbidden")
        if "group_id" in changes and changes["group_id"] is not None:
            group = store.owned_group(db, owner, changes["group_id"])
            values = changes | {"group_id": group["id"]}
        else:
            values = changes
        selected = profile | values
        db.execute(
            """
            UPDATE profiles SET remark=%s,relation_tag=%s,group_id=%s,reminder_birthday=%s,
                reminder_change=%s,updated_at=%s,version=version+1 WHERE id=%s
            """,
            (
                selected["remark"],
                selected["relation_tag"],
                selected["group_id"],
                selected["reminder_birthday"],
                selected["reminder_change"],
                now,
                profile["id"],
            ),
        )
        return store.profile_views(db, crypto, owner, now, profile_id)[0]

    return change(request, customer, key, body, update)


@router.delete("/profiles/{profile_id}")
def delete_profile(request: Request, customer: Customer, key: KEY, profile_id: str):
    def delete(db, _crypto, owner, now):
        profile = store.active_profile(db, owner, profile_id)
        if profile["is_self"]:
            raise ApiError("forbidden")
        db.execute(
            "UPDATE profiles SET deleted_at=%s,deleted_by=%s,updated_at=%s,version=version+1 WHERE id=%s",
            (now, owner, now, profile["id"]),
        )
        return {"restore_until": (now + store.RETENTION).isoformat()}

    return change(request, customer, key, Empty(), delete)


@router.post("/profiles/{profile_id}/restore")
def restore_profile(request: Request, customer: Customer, key: KEY, profile_id: str):
    def restore(db, crypto, owner, now):
        store.restore_profile(db, owner, profile_id, now)
        return store.profile_views(db, crypto, owner, now, profile_id)[0]

    return change(request, customer, key, Empty(), restore)


@router.get("/profiles/{profile_id}/addresses")
def address_list(request: Request, customer: Customer, profile_id: str):
    def list_for_profile(db, crypto, owner, _now):
        profile = store.active_profile(db, owner, profile_id)
        return {
            "addresses": [
                store.address_view(crypto, row)
                for row in store.addresses(db, profile["id"])
            ],
            "limit": store.ADDRESS_LIMIT,
        }

    return read(request, customer, list_for_profile)


@router.post("/profiles/{profile_id}/addresses")
def create_address(
    request: Request, customer: Customer, key: KEY, profile_id: str, body: AddressInput
):
    return save_address(request, customer, key, profile_id, body)


@router.patch("/profiles/{profile_id}/addresses/{address_id}")
def modify_address(
    request: Request,
    customer: Customer,
    key: KEY,
    profile_id: str,
    address_id: UUID,
    body: AddressInput,
):
    return save_address(request, customer, key, profile_id, body, address_id)


def save_address(
    request: Request,
    customer: Customer,
    key: KEY,
    profile_id: str,
    body: AddressInput,
    address_id: UUID | None = None,
):
    def save(db, crypto, owner, now):
        profile = store.active_profile(db, owner, profile_id)
        return store.persist_address(db, crypto, profile["id"], body, now, address_id)

    return change(request, customer, key, body, save)


@router.delete("/profiles/{profile_id}/addresses/{address_id}")
def delete_address(
    request: Request, customer: Customer, key: KEY, profile_id: str, address_id: UUID
):
    def delete(db, _crypto, owner, now):
        profile = store.active_profile(db, owner, profile_id)
        row = store.owned_address(db, profile["id"], address_id)
        store.remove_address(db, profile["id"], row, owner, now)
        return {"deleted": True}

    return change(request, customer, key, Empty(), delete)


@router.put("/profiles/{profile_id}/addresses/{address_id}/default")
def default_address(
    request: Request, customer: Customer, key: KEY, profile_id: str, address_id: UUID
):
    def select(db, crypto, owner, now):
        profile = store.active_profile(db, owner, profile_id)
        address = store.owned_address(db, profile["id"], address_id)
        store.set_default(db, profile["id"], address["id"], now)
        return store.address_view(crypto, address | {"is_default": True})

    return change(request, customer, key, Empty(), select)


def preference_view(db, owner):
    row = (
        db.execute(
            "SELECT notifications,palette,appearance,view,grouped FROM preferences WHERE customer_id=%s AND deleted_at IS NULL",
            (owner,),
        ).fetchone()
        or {}
    )
    defaults = PreferencesChanges(
        palette="element",
        appearance="system",
        view="grid",
        grouped=True,
        notifications=NotificationChanges(),
    ).model_dump()
    saved = row.get("notifications") or {}
    return {
        **{
            key: row[key] if row.get(key) is not None else defaults[key]
            for key in ("palette", "appearance", "view", "grouped")
        },
        "notifications": {
            topic: {
                channel: (saved.get(topic) or {}).get(channel) is True
                for channel in values
            }
            for topic, values in defaults["notifications"].items()
        },
    }


@router.get("/preferences")
def preferences(request: Request, customer: Customer):
    return read(
        request, customer, lambda db, _crypto, owner, _now: preference_view(db, owner)
    )


@router.patch("/preferences")
def update_preferences(
    request: Request, customer: Customer, key: KEY, body: PreferencesChanges
):
    patch = body.model_dump(exclude_unset=True)
    if not patch or None in patch.values():
        raise ApiError("validation_failed")

    def update(db, _crypto, owner, now):
        old = preference_view(db, owner)
        merged = old | patch
        notifications = {
            topic: values | patch.get("notifications", {}).get(topic, {})
            for topic, values in old["notifications"].items()
        }
        db.execute(
            """
            INSERT INTO preferences(customer_id,notifications,palette,appearance,view,grouped)
            VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT (customer_id) DO UPDATE SET notifications=EXCLUDED.notifications,palette=EXCLUDED.palette,
                appearance=EXCLUDED.appearance,view=EXCLUDED.view,grouped=EXCLUDED.grouped,
                updated_at=%s,version=preferences.version+1,deleted_at=NULL,deleted_by=NULL
            """,
            (
                owner,
                Jsonb(notifications),
                merged["palette"],
                merged["appearance"],
                merged["view"],
                merged["grouped"],
                now,
            ),
        )
        if outreach_config.enabled():
            consents.from_account(
                db,
                owner,
                old["notifications"],
                notifications,
                patch.get("notifications", {}),
                now,
            )
        return merged | {"notifications": notifications}

    return change(request, customer, key, body, update)
