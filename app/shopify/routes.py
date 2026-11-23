import hmac
import json
import os
import re
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from kombu.exceptions import OperationalError as QueueError
from sqlalchemy.exc import OperationalError as DatabaseError

from app.core.errors import ApiError
from app.shopify.signatures import (
    verify_app_proxy,
    verify_webhook_digest,
    webhook_header_digest,
)
from app.shopify.topics import (
    FULFILLMENT_UPDATE,
    ORDERS_PAID,
    TOPICS,
    fulfillment_state,
    paid_order_reference,
    resource,
)
from app.shopify.webhooks import TASK_NAME, webhook_inbox

router = APIRouter()


def _setting(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ApiError("service_paused")
    return value


def _verified_proxy(
    request: Request, *, allow_missing_customer: bool = False
) -> dict[str, str]:
    secret = _setting("ORFATE_SHOPIFY_APP_PROXY_SECRET").encode()
    shop = _setting("ORFATE_SHOPIFY_SHOP_DOMAIN").lower()
    try:
        query = request.scope["query_string"].decode("ascii")
        params = verify_app_proxy(
            query, secret, allow_missing_customer=allow_missing_customer
        )
    except UnicodeError as error:
        raise ApiError("app_proxy_signature_invalid") from error
    except PermissionError as error:
        raise ApiError(error.args[0]) from error
    if params["shop"] != shop:
        raise ApiError("app_proxy_signature_invalid")
    return params


async def proxy_identity(request: Request) -> str | None:
    return _verified_proxy(request)["logged_in_customer_id"] or None


@router.get("/proxy/v1/ping")
async def proxy_ping(_customer: Annotated[str | None, Depends(proxy_identity)]):
    return {"status": "ok"}


@router.get("/proxy/v1/identity-probe", include_in_schema=False)
async def proxy_identity_probe(request: Request):
    if os.environ.get("ORFATE_SHOPIFY_IDENTITY_PROBE") != "true":
        raise ApiError("not_found")
    customer = _verified_proxy(request, allow_missing_customer=True).get(
        "logged_in_customer_id"
    )
    state = "missing" if customer is None else "present" if customer else "empty"
    return JSONResponse(
        {"customer_parameter": state}, headers={"Cache-Control": "no-store"}
    )


def _publish(delivery_id: str) -> None:
    _setting("ORFATE_CELERY_BROKER_URL")
    from app.tasks import app

    app.send_task(TASK_NAME, args=(delivery_id,), retry=False, ignore_result=True)


def _header(request: Request, name: str) -> str:
    values = request.headers.getlist(name)
    return values[0] if len(values) == 1 else ""


def accept_webhook(
    delivery_id: str,
    topic: str,
    source_event_id=None,
    resource_gid=None,
    order_reference=None,
    fulfillment_status=None,
) -> None:
    webhook_inbox().accept(
        delivery_id,
        topic,
        _publish,
        source_event_id=source_event_id,
        resource_gid=resource_gid,
        order_reference=order_reference,
        fulfillment_status=fulfillment_status,
    )


@router.post("/webhooks/shopify")
async def webhook(request: Request):
    secret = _setting("ORFATE_SHOPIFY_WEBHOOK_SECRET").encode()
    shop = _setting("ORFATE_SHOPIFY_SHOP_DOMAIN").lower()
    topic = _header(request, "x-shopify-topic")
    content = bytearray()
    size = 0
    try:
        expected = webhook_header_digest(_header(request, "x-shopify-hmac-sha256"))
        signature = hmac.new(secret, digestmod="sha256")
        async for chunk in request.stream():
            size += len(chunk)
            if size > 2_000_000:
                raise ApiError("validation_failed")
            if topic in TOPICS:
                content.extend(chunk)
            signature.update(chunk)
        verify_webhook_digest(signature.digest(), expected)
    except PermissionError as error:
        raise ApiError("webhook_signature_invalid") from error
    if _header(request, "x-shopify-shop-domain") != shop:
        raise ApiError("webhook_signature_invalid")

    delivery_id = _header(request, "x-shopify-webhook-id")
    source_event = _header(request, "x-shopify-event-id") or None
    if (
        not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", delivery_id)
        or not re.fullmatch(r"[a-z][a-z0-9_]*(?:/[a-z][a-z0-9_]*)+", topic)
        or len(topic) > 128
        or (source_event and not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", source_event))
    ):
        raise ApiError("validation_failed")
    try:
        try:
            body = json.loads(content) if topic in TOPICS else {}
            target = resource(topic, body)
            reference = paid_order_reference(body) if topic == ORDERS_PAID else None
            state = fulfillment_state(body) if topic == FULFILLMENT_UPDATE else None
        except (ValueError, AttributeError, UnicodeError) as error:
            raise ApiError("validation_failed") from error
        await run_in_threadpool(
            accept_webhook, delivery_id, topic, source_event, target, reference, state
        )
    except (QueueError, DatabaseError) as error:
        raise ApiError("service_paused") from error
    return Response(status_code=200)
