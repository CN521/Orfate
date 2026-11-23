import hmac
import os
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Header

from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto

CartToken = Annotated[str | None, Header(alias="X-Orfate-Cart-Token", max_length=160)]
TOKEN = re.compile(r"v1\.([0-9]{1,12})\.([A-Za-z0-9_-]{43})\.([a-f0-9]{64})")
LIFETIME = timedelta(days=30)


def ready():
    if os.environ.get("ORFATE_STOREFRONT_BAG_ENABLED") != "true":
        raise ApiError("service_paused")
    return configured_crypto()


def issue(crypto, now):
    expires = int((now + LIFETIME).timestamp())
    nonce = secrets.token_urlsafe(32)
    signature = crypto.digest("anonymous_bag_signature", [expires, nonce]).hex()
    return f"v1.{expires}.{nonce}.{signature}"


def verified(crypto, token, now):
    match = TOKEN.fullmatch(token or "")
    if not match:
        raise ApiError("cart_token_invalid")
    expires, nonce, signature = match.groups()
    timestamp = int(expires)
    expected = crypto.digest("anonymous_bag_signature", [timestamp, nonce]).hex()
    if (
        not hmac.compare_digest(signature, expected)
        or not now.timestamp() < timestamp <= (now + LIFETIME).timestamp()
    ):
        raise ApiError("cart_token_invalid")
    return crypto.digest("anonymous_bag_lookup", nonce), datetime.fromtimestamp(
        timestamp, UTC
    )
