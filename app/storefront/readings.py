import os
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from redis import Redis
from redis.exceptions import RedisError

from app.algorithms.engine_adapter import EngineInputError, reading
from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.outreach import config as outreach_config
from app.outreach import current
from app.reading_ai import workflow as interpretation
from app.shopify.routes import proxy_identity
from app.storefront import readings_store as store
from app.storefront.accounts import KEY, connect
from app.storefront.reading_inputs import (
    Birth,
    ClaimInput,
    ReadingInput,
    now_utc,
    place_results,
)
from app.storefront.receipts import once

router = APIRouter(prefix="/proxy/v1")
Identity = Annotated[str | None, Depends(proxy_identity)]
GuestCode = Annotated[str | None, Header(alias="X-Orfate-Guest-Code", max_length=32)]
TAKE_RATE_SLOT = """
for i,k in ipairs(KEYS) do
    if tonumber(redis.call('GET', k) or '0') >= tonumber(ARGV[2*i-1]) then return 0 end
end
for i,k in ipairs(KEYS) do
    if redis.call('INCR', k) == 1 then redis.call('EXPIRE', k, ARGV[2*i]) end
end
return 1
"""


def ready():
    if os.environ.get("ORFATE_STOREFRONT_READINGS_ENABLED") != "true":
        raise ApiError("service_paused")
    return configured_crypto()


def client_scope(request, identity, crypto):
    if identity:
        return crypto.digest("reading_actor", ["customer", identity])
    return crypto.digest(
        "reading_actor", ["guest", request.client.host if request.client else "unknown"]
    )


@lru_cache(maxsize=2)
def rate_cache(url):
    return Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)


def limit(scope, periods, now):
    url = os.environ.get("ORFATE_CELERY_BROKER_URL")
    if not url:
        raise ApiError("service_paused")
    stamp = int(now.timestamp())
    keys = [
        f"orfate:reading:{scope.hex()}:{window}:{stamp // window}"
        for window, _ in periods
    ]
    args = [item for window, maximum in periods for item in (maximum, window)]
    try:
        if not rate_cache(url).eval(TAKE_RATE_SLOT, len(keys), *keys, *args):
            raise ApiError("rate_limited")
    except RedisError as error:
        raise ApiError("service_paused") from error


def calculate(request, identity, scope, inputs, now):
    limit(scope, [(86400, 20)] if identity else [(60, 3), (86400, 10)], now)
    try:
        return request.app.state.algorithm_pool.run(reading, inputs, now)
    except EngineInputError as error:
        raise ApiError(error.code) from error


def limit_queries(crypto, scope, now):
    limit(crypto.digest("reading_query_bucket", scope.hex()), [(60, 120)], now)


def response(value):
    return JSONResponse(value, headers={"Cache-Control": "no-store"})


def write(
    request,
    identity,
    request_key,
    route,
    payload,
    operation,
    *,
    queue_interpretation=True,
):
    crypto = ready()
    scope = client_scope(request, identity, crypto)
    values = payload if isinstance(payload, dict) else payload.model_dump()
    with connect() as connection:
        customer = store.owner(connection, identity) if identity else None
        now = now_utc()

        def act():
            limit_queries(crypto, scope, now)
            return operation(connection, crypto, customer, scope, now)

        value, replayed = once(
            connection, crypto, scope, request_key, route, values, now, act
        )
    if not replayed and queue_interpretation:
        interpretation.kick()
    return response(value)


@router.get("/places")
def places(
    request: Request,
    identity: Identity,
    q: Annotated[str, Query(max_length=80)] = "",
    country: Annotated[str | None, Query(pattern=r"^[A-Z]{2}$")] = None,
    parent: Annotated[str | None, Query(max_length=64)] = None,
):
    crypto = ready()
    scope = client_scope(request, identity, crypto)
    limit_queries(crypto, scope, now_utc())
    return response({"places": place_results(q, country, parent)})


@router.get("/reading-relationships")
def relationship_tags(request: Request, identity: Identity):
    crypto = ready()
    scope = client_scope(request, identity, crypto)
    limit_queries(crypto, scope, now_utc())
    with connect() as connection:
        customer = store.owner(connection, identity)
        rows = connection.execute(
            """
            SELECT DISTINCT relation_tag FROM profiles
            WHERE owner_customer_id=%s AND deleted_at IS NULL AND relation_tag IS NOT NULL
            ORDER BY relation_tag
        """,
            (customer,),
        ).fetchall()
    return response({"tags": [row["relation_tag"] for row in rows]})


def update(
    request, identity, connection, crypto, scope, profile, submission, inputs, now
):
    store.require_local(profile)
    fingerprint = crypto.digest(
        "birth_fingerprint", store.birth_record(submission, inputs)
    )
    if profile["birth_fingerprint"] == fingerprint:
        return store.current_reading(
            connection,
            crypto,
            profile,
            status="recalc_no_change",
            recalc_remaining=store.attempts_left(connection, profile, now),
        )
    store.take_attempt(connection, profile, now)
    result = calculate(request, identity, scope, inputs, now)
    store.store_birth(connection, crypto, profile, submission, inputs, now)
    connection.execute(
        "UPDATE profiles SET birth_md=%s,updated_at=%s,version=version+1 WHERE id=%s",
        (store.month_day(submission.birth), now, profile["id"]),
    )
    store.retire_reading(connection, profile, now)
    row = store.store_reading(
        connection,
        crypto,
        result,
        profile,
        now,
        for_self=profile["is_self"],
        lang=submission.lang,
    )
    return store.view(
        crypto,
        row,
        profile_id=profile["profile_no"],
        recalc_remaining=store.attempts_left(connection, profile, now),
    )


@router.post("/readings")
def create_reading(
    request: Request, identity: Identity, item: ReadingInput, request_key: KEY
):
    def create(connection, crypto, customer, scope, now):
        inputs = item.birth.engine_input(now)
        if customer is None:
            row = store.store_reading(
                connection,
                crypto,
                calculate(request, identity, scope, inputs, now),
                None,
                now,
                for_self=item.subject == "self",
                lang=item.lang,
            )
            return store.register_guest(connection, crypto, row, item, inputs, now)
        matches = {
            row["profile_no"]
            for row in store.candidates(connection, crypto, customer, item)
        }
        if matches and (
            item.duplicate_action is None
            or (item.subject == "self" and item.duplicate_action == "create")
        ):
            raise ApiError(
                "duplicate_profile",
                {"profiles": sorted(matches), "can_create": item.subject == "other"},
            )
        if item.duplicate_action in ("view", "update"):
            if item.profile_id not in matches:
                raise ApiError("not_found")
            profile = store.get_profile(connection, customer, item.profile_id)
            store.require_local(profile)
            if item.duplicate_action == "view":
                return store.current_reading(connection, crypto, profile)
            return update(
                request, identity, connection, crypto, scope, profile, item, inputs, now
            )
        profile = store.create_profile(connection, customer, item)
        result = calculate(request, identity, scope, inputs, now)
        store.store_birth(connection, crypto, profile, item, inputs, now)
        return store.view(
            crypto,
            store.store_reading(
                connection,
                crypto,
                result,
                profile,
                now,
                for_self=item.subject == "self",
                lang=item.lang,
            ),
            profile_id=profile["profile_no"],
            recalc_remaining=store.MONTHLY_LIMIT,
        )

    return write(request, identity, request_key, "readings", item, create)


@router.get("/readings/{reading_id}")
def read_reading(
    request: Request, identity: Identity, reading_id: UUID, guest_code: GuestCode = None
):
    crypto = ready()
    now = now_utc()
    limit_queries(crypto, client_scope(request, identity, crypto), now)
    with connect() as connection:
        row = store.accessible_reading(
            connection, crypto, reading_id, identity, guest_code, now
        )
        if row["profile_no"]:
            if (
                outreach_config.enabled()
                and row["valid_until"]
                and row["valid_until"] <= now
            ):
                current.refresh(
                    connection,
                    crypto,
                    row["profile_id"],
                    now,
                    lambda birth, at: request.app.state.algorithm_pool.run(
                        reading, birth, at
                    ),
                    on_read=True,
                )
                result = store.current_reading(
                    connection,
                    crypto,
                    {
                        "id": row["profile_id"],
                        "profile_no": row["profile_no"],
                    },
                )
            else:
                result = store.view(crypto, row, profile_id=row["profile_no"])
        else:
            result = store.view(
                crypto, row, guest_expires_at=row["expires_at"].isoformat()
            )
            if (
                outreach_config.enabled()
                and row["valid_until"]
                and row["valid_until"] <= now
            ):
                result["reading"]["current_demand"] = None
    return response(result)


@router.get("/readings/{reading_id}/text")
def read_interpretation(
    request: Request,
    identity: Identity,
    reading_id: UUID,
    after: Annotated[int, Query(ge=0, le=interpretation.MAX_BODY)] = 0,
    generation: Annotated[int | None, Query(ge=1)] = None,
    lang: Annotated[str, Query(max_length=16)] = "en",
    guest_code: GuestCode = None,
):
    crypto = ready()
    now = now_utc()
    limit_queries(crypto, client_scope(request, identity, crypto), now)
    with connect() as connection:
        row = store.accessible_reading(
            connection, crypto, reading_id, identity, guest_code, now
        )
        result = interpretation.text_view(
            connection, crypto, row, after, generation, lang=lang
        )
    return response(result)


@router.get("/profiles/{profile_id}/recalc")
def recalc_details(request: Request, identity: Identity, profile_id: str):
    crypto = ready()
    limit_queries(crypto, client_scope(request, identity, crypto), now_utc())
    with connect() as connection:
        profile = store.get_profile(
            connection, store.owner(connection, identity), profile_id
        )
        store.require_local(profile)
        left = store.attempts_left(connection, profile, now_utc())
        if not left:
            raise ApiError("recalc_limit_reached")
        if profile["birth_enc"] is None:
            raise ApiError("not_found")
        result = {
            "birth": store.decrypt_birth(crypto, profile)["birth"],
            "recalc_remaining": left,
        }
    return response(result)


@router.post("/profiles/{profile_id}/recalc")
def recalculate(
    request: Request,
    identity: Identity,
    profile_id: str,
    birth: Birth,
    request_key: KEY,
):
    if not identity:
        raise ApiError("login_required")

    def recalc(connection, crypto, customer, scope, now):
        profile = store.get_profile(connection, customer, profile_id)
        return update(
            request,
            identity,
            connection,
            crypto,
            scope,
            profile,
            ReadingInput(birth=birth),
            birth.engine_input(now),
            now,
        )

    return write(
        request, identity, request_key, f"profiles/{profile_id}/recalc", birth, recalc
    )


@router.post("/readings/claim")
def claim(request: Request, identity: Identity, item: ClaimInput, request_key: KEY):
    if not identity:
        raise ApiError("login_required")

    def claim_once(connection, crypto, customer, _scope, now):
        digest = store.guest_digest(crypto, item.guest_code)
        if digest is None:
            raise ApiError("not_found")
        guest = connection.execute(
            """
            SELECT r.id,r.public_id,r.result_enc,g.birth_enc
            FROM guest_readings g JOIN readings r ON r.id=g.reading_id
            WHERE g.reading_no_hash=%s AND g.expires_at>%s AND g.deleted_at IS NULL AND g.claim_status='unclaimed'
            FOR UPDATE OF g
        """,
            (digest, now),
        ).fetchone()
        if not guest or guest["birth_enc"] is None:
            raise ApiError("not_found")
        saved = crypto.decrypt(
            "birth",
            "guest_readings",
            "birth_enc",
            guest["public_id"],
            guest["birth_enc"],
        )
        payload = saved["submission"]
        # Claiming another person's reading cannot relabel it as the account holder.
        if item.subject is not None and item.subject != payload["subject"]:
            raise ApiError("validation_failed", {"fields": ["subject"]})
        if item.name is not None and payload["subject"] == "other":
            payload["name"] = item.name
        submission = ReadingInput.model_validate(payload)
        matches = (
            store.candidates(connection, crypto, customer, submission)
            if submission.subject == "self"
            else []
        )
        if matches:
            if not item.confirm_replace:
                raise ApiError("profile_replace_confirmation_required")
            profile = store.get_profile(connection, customer, matches[0]["profile_no"])
            store.require_local(profile)
            store.take_attempt(connection, profile, now)
            store.retire_reading(connection, profile, now)
            connection.execute(
                "UPDATE profiles SET birth_md=%s,updated_at=%s,version=version+1 WHERE id=%s",
                (store.month_day(submission.birth), now, profile["id"]),
            )
        else:
            profile = store.create_profile(connection, customer, submission)
        store.store_birth(
            connection, crypto, profile, submission, saved["resolved"], now
        )
        connection.execute(
            """
            UPDATE readings SET profile_id=%s,reading_no=%s,updated_at=%s,version=version+1 WHERE id=%s
        """,
            (profile["id"], str(guest["public_id"]), now, guest["id"]),
        )
        connection.execute(
            """
            UPDATE guest_readings SET claim_status='claimed',claimed_profile_id=%s,birth_enc=NULL,
                updated_at=%s,version=version+1 WHERE reading_id=%s
        """,
            (profile["id"], now, guest["id"]),
        )
        return store.view(
            crypto,
            guest,
            profile_id=profile["profile_no"],
            recalc_remaining=store.attempts_left(connection, profile, now),
        )

    return write(request, identity, request_key, "readings/claim", item, claim_once)
