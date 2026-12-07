import os
from urllib.parse import urlsplit

from app.core.errors import ApiError

TOPICS = ("element_changes", "new_pieces", "promotions")
DEFAULT_KLAVIYO_BASE_URL = "https://a.klaviyo.com/api"
KLAVIYO_REVISION = "2024-10-15"


def enabled():
    return os.environ.get("ORFATE_LOCAL_ELEMENT_EMAIL_ENABLED") == "true"


def klaviyo_enabled():
    return os.environ.get("ORFATE_KLAVIYO_ENABLED") == "true"


def klaviyo_base_url():
    value = os.environ.get("ORFATE_KLAVIYO_BASE_URL", DEFAULT_KLAVIYO_BASE_URL).strip()
    target = urlsplit(value)
    if (
        target.scheme != "https"
        or not target.hostname
        or target.username is not None
        or target.password is not None
        or target.query
        or target.fragment
    ):
        raise ApiError("service_paused")
    return value.rstrip("/")


def preference_origin():
    value = os.environ.get(
        "ORFATE_LOCAL_ELEMENT_EMAIL_ORIGIN", "http://127.0.0.1:4178"
    ).strip()
    target = urlsplit(value)
    local_http = target.scheme == "http" and target.hostname in (
        "127.0.0.1",
        "localhost",
    )
    public_https = target.scheme == "https" and bool(target.hostname)
    if (
        not (local_http or public_https)
        or target.username is not None
        or target.password is not None
        or target.path not in ("", "/")
        or target.query
        or target.fragment
    ):
        raise ApiError("service_paused")
    return value.rstrip("/")


def cap(key, default, upper):
    try:
        value = int(os.environ.get("ORFATE_LOCAL_EMAIL_" + key, default))
    except ValueError as error:
        raise ApiError("service_paused") from error
    if not 1 <= value <= upper:
        raise ApiError("service_paused")
    return value
