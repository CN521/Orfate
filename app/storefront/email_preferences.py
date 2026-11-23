import os
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.outreach import consents, klaviyo_webhooks, preferences_link
from app.outreach.config import enabled
from app.storefront.accounts import connect
from app.storefront.reading_inputs import now_utc
from app.storefront.readings import Identity, client_scope, limit_queries, response

router = APIRouter()
EmailTopic = Literal["element_changes", "new_pieces", "promotions"]


class LinkAccess(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Annotated[str, Field(min_length=1, max_length=512)]


class LinkChange(LinkAccess):
    emails: dict[EmailTopic, Annotated[bool, Field(strict=True)]]


def manage(request, identity, token, changes=None):
    if not enabled():
        raise ApiError("service_paused")
    crypto = configured_crypto()
    now = now_utc()
    limit_queries(crypto, client_scope(request, identity, crypto), now)
    owner, generation = preferences_link.from_link(crypto, token, now)
    with connect() as db:
        preferences_link.lock_contact(db, owner, generation)
        saved = consents.email_settings(db, owner)
        latest = consents.latest(db, owner)
        subscribed = bool(latest and latest["granted"])
        if changes is not None:
            if not subscribed and any(changes.values()):
                raise ApiError("forbidden")
            if changes:
                consents.set_email_settings(db, owner, changes, now)
                saved |= changes
                if subscribed and not any(saved.values()):
                    consents.record(db, owner, False, "email_preferences_link", now)
                    subscribed = False
        return response(
            {
                "subscribed": subscribed,
                "emails": saved if subscribed else dict.fromkeys(saved, False),
            }
        )


@router.post("/proxy/v1/preferences/email-link")
def email_settings(request: Request, identity: Identity, body: LinkAccess):
    return manage(request, identity, body.token)


@router.patch("/proxy/v1/preferences/email-link")
def change_email_settings(request: Request, identity: Identity, body: LinkChange):
    return manage(request, identity, body.token, body.emails)


def apply_webhook(events, now):
    with connect() as db:
        klaviyo_webhooks.apply_unsubscribes(db, events, now)
    return response({"received": True})


@router.post("/webhooks/klaviyo")
async def unsubscribe(request: Request):
    secret = os.environ.get("ORFATE_KLAVIYO_WEBHOOK_SECRET")
    account = os.environ.get("ORFATE_KLAVIYO_WEBHOOK_ACCOUNT")
    if not enabled() or not secret or not account:
        raise ApiError("service_paused")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 512 * 1024:
            raise ApiError("validation_failed")
        raw.extend(chunk)
    now = now_utc()
    entries = klaviyo_webhooks.events(raw, request.headers, secret, account, now)
    return await run_in_threadpool(apply_webhook, entries, now)
