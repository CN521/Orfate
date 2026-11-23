from hashlib import sha256

from fastapi import APIRouter, Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.orders import aftersale_media as media
from app.orders import aftersales
from app.orders.aftersale_inputs import Application, CaseNo, Cursor, Ticket
from app.storefront.accounts import KEY, connect
from app.storefront.bag import Customer
from app.storefront.orders import account
from app.storefront.reading_inputs import now_utc
from app.storefront.readings import client_scope, limit_queries, response
from app.storefront.receipts import once

router = APIRouter(prefix="/proxy/v1/aftersales")


def ready(request, identity):
    if not aftersales.enabled():
        raise ApiError("service_paused")
    crypto = configured_crypto()
    now = now_utc()
    limit_queries(crypto, client_scope(request, identity, crypto), now)
    return crypto, now


@router.get("")
def listing(request: Request, identity: Customer, before: Cursor = None):
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        return response(aftersales.list_cases(db, owner=owner, before=before))


@router.get("/evidence")
def attachment(request: Request, identity: Customer, ticket: Ticket):
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        mime, raw = media.read(db, crypto, ticket, owner, "customer", now)
    return media.reply(mime, raw, request.headers.get("range"))


@router.get("/{no}")
def detail(request: Request, identity: Customer, no: CaseNo):
    crypto, now = ready(request, identity)
    with connect() as db:
        owner = account(db, crypto, identity, now)
        row = aftersales.record(db, no, owner=owner)
        return response(aftersales.view(db, crypto, row, owner, "customer", now))


def apply(identity, key, raw, crypto, now):
    try:
        body = Application.model_validate_json(raw)
    except ValidationError as error:
        fields = sorted(
            {str(issue["loc"][0]) for issue in error.errors() if issue["loc"]}
        )
        raise ApiError("validation_failed", {"fields": fields}) from error
    value = body.model_dump(exclude={"evidence"})
    value["evidence"] = [
        (item.mime, sha256(item.content.encode()).hexdigest()) for item in body.evidence
    ]
    with connect() as db:
        owner = account(db, crypto, identity, now)
        result, _ = once(
            db,
            crypto,
            crypto.digest("aftersale_owner", owner),
            key,
            "POST /aftersales",
            value,
            now,
            lambda: aftersales.submit(
                db, crypto, owner, body, media.validate(body.evidence), now
            ),
        )
        row = aftersales.record(db, result["aftersale_no"], owner=owner)
        return response(aftersales.view(db, crypto, row, owner, "customer", now))


@router.post("")
async def submit(request: Request, identity: Customer, key: KEY):
    crypto, now = await run_in_threadpool(ready, request, identity)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > media.BODY_LIMIT:
            raise ApiError("aftersale_evidence_invalid")
        raw.extend(chunk)
    return await run_in_threadpool(apply, identity, key, raw, crypto, now)
