import os
from urllib.parse import urlsplit

from app.core.errors import ApiError

TOPICS = ("element_changes", "new_pieces", "promotions")


def enabled():
    return os.environ.get("ORFATE_LOCAL_ELEMENT_EMAIL_ENABLED") == "true"


def preference_origin():
    value = os.environ.get("ORFATE_LOCAL_ELEMENT_EMAIL_ORIGIN", "http://127.0.0.1:4178")
    target = urlsplit(value)
    if (
        target.scheme != "http"
        or target.hostname not in ("127.0.0.1", "localhost")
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
