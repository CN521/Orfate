import base64
import binascii
import hmac
import re
import time
from urllib.parse import parse_qsl

MAX_SKEW_SECONDS = 300
PROXY_FIELDS = ("signature", "shop", "timestamp", "path_prefix")
CUSTOMER_FIELD = "logged_in_customer_id"


def verify_app_proxy(
    query_string: str,
    secret: bytes,
    now: float | None = None,
    *,
    allow_missing_customer: bool = False,
) -> dict[str, str]:
    """Volume 4 §4.1 and Shopify's App Proxy authentication examples."""
    try:
        pairs = parse_qsl(
            query_string, keep_blank_values=True, strict_parsing=True, errors="strict"
        )
    except ValueError as error:
        raise PermissionError("app_proxy_signature_invalid") from error
    params: dict[str, list[str]] = {}
    for key, value in pairs:
        params.setdefault(key, []).append(value)
    if any(len(params.get(key, ())) != 1 for key in PROXY_FIELDS):
        raise PermissionError("app_proxy_signature_invalid")
    customers = params.get(CUSTOMER_FIELD, [])
    if len(customers) > 1 or (not customers and not allow_missing_customer):
        raise PermissionError("app_proxy_signature_invalid")

    signature = params.pop("signature")[0]
    message = "".join(
        sorted(f"{key}={','.join(values)}" for key, values in params.items())
    )
    expected = hmac.digest(secret, message.encode(), "sha256").hex()
    if not re.fullmatch(r"[0-9a-f]{64}", signature) or not hmac.compare_digest(
        expected, signature
    ):
        raise PermissionError("app_proxy_signature_invalid")
    timestamp = params["timestamp"][0]
    if not re.fullmatch(r"[0-9]{1,12}", timestamp):
        raise PermissionError("app_proxy_timestamp_expired")
    if abs((time.time() if now is None else now) - int(timestamp)) > MAX_SKEW_SECONDS:
        raise PermissionError("app_proxy_timestamp_expired")
    if customers and not re.fullmatch(r"[0-9]*", customers[0]):
        raise PermissionError("app_proxy_signature_invalid")
    return {key: ",".join(values) for key, values in params.items()}


def webhook_header_digest(header: str) -> bytes:
    try:
        digest = base64.b64decode(header, validate=True)
    except (binascii.Error, ValueError) as error:
        raise PermissionError("webhook_signature_invalid") from error
    if len(digest) != 32:
        raise PermissionError("webhook_signature_invalid")
    return digest


def verify_webhook_digest(actual: bytes, expected: bytes) -> None:
    if not hmac.compare_digest(actual, expected):
        raise PermissionError("webhook_signature_invalid")


def verify_webhook(raw_body: bytes, header_hmac: str, secret: bytes) -> None:
    verify_webhook_digest(
        hmac.digest(secret, raw_body, "sha256"), webhook_header_digest(header_hmac)
    )
