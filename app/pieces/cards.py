import base64
import os
import re
from urllib.parse import parse_qs, urlsplit

from app.core.errors import ApiError
from app.core.random_codes import format_code, normalize_code, valid_code


def lookup_key():
    try:
        key = base64.b64decode(
            os.environ["ORFATE_LOCAL_PIECE_LOOKUP_KEY"], validate=True
        )
        if len(key) != 32:
            raise ValueError
    except (KeyError, ValueError) as error:
        raise ApiError("service_paused") from error
    return key


def card_code(raw):
    if not re.fullmatch(r"[A-Za-z0-9\s-]+", raw):
        return None
    value = normalize_code(raw)
    return format_code(value) if valid_code(value, 12) else None


def scanned_card(raw):
    text = raw.strip()
    if "?" in text or "#" in text:
        try:
            link = urlsplit(text)
            fields = parse_qs(link.query).get("code", []) + parse_qs(link.fragment).get(
                "code", []
            )
            if link.path.rstrip("/") != "/pages/verify" or len(fields) != 1:
                raise ValueError
            text = fields[0]
        except ValueError as error:
            raise ApiError("packing_card_invalid") from error
    code = card_code(text)
    if code is None:
        raise ApiError("packing_card_invalid")
    return code


def verify_link():
    link = os.environ.get(
        "ORFATE_LOCAL_CARD_VERIFY_URL", "http://127.0.0.1:4178/pages/verify"
    )
    try:
        url = urlsplit(link)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username
            or url.password
            or url.path.rstrip("/") != "/pages/verify"
            or url.query
            or url.fragment
        ):
            raise ValueError
    except ValueError as error:
        raise ApiError("service_paused") from error
    return link
