import base64
import hmac
import os
import re
import struct
import time
from typing import Annotated

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.core.errors import ApiError
from app.core.random_codes import (
    format_code,
    normalize_code,
    piece_code_hash,
    valid_code,
)
from app.pieces.numbering import PieceNumber
from app.pieces.photos import read_piece_photo
from app.storefront.accounts import connect
from app.storefront.catalog_data import image_url
from app.storefront.readings import Identity, response
from app.storefront.verify_limits import VerifyLimits

router = APIRouter(prefix="/proxy/v1")
NUMBER = TypeAdapter(PieceNumber)
CODE_INPUT = re.compile(r"[A-Za-z0-9\s-]+")
NUMBER_SEPARATORS = str.maketrans("‑–—−", "----")
PHOTO_TTL = 900
PHOTO_SCOPE = b"orfate:verify:photo:v1"
PHOTO_FIELDS = struct.Struct("!QQQQ")
MEDIA_HEADERS = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
ACTIVE_PIECE = """
FROM pieces p JOIN piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id
WHERE p.deleted_at IS NULL AND p.status<>'retired'
  AND c.deleted_at IS NULL AND c.status='active'
"""
PHOTO_SCOPE_SQL = """
    FROM piece_photos ph
    JOIN shipments s ON s.id=ph.shipment_id AND s.deleted_at IS NULL AND s.shipped_at IS NOT NULL
    JOIN media_files f ON f.id=ph.file_id AND f.type='piece_photo' AND f.visibility='private'
        AND f.record_type='piece' AND f.record_id=p.id AND f.deleted_at IS NULL
        AND (f.retain_until IS NULL OR f.retain_until>now())
    WHERE ph.piece_id=p.id AND ph.shipment_id=c.shipment_id AND ph.deleted_at IS NULL
      AND EXISTS (SELECT 1 FROM order_items i WHERE i.order_id=s.order_id
                    AND i.piece_id=p.id AND i.deleted_at IS NULL)
"""


class VerifyInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    piece_no: Annotated[str, Field(max_length=100)]
    random_code: Annotated[str, Field(max_length=80)]


def ready():
    if os.environ.get("ORFATE_STOREFRONT_VERIFY_ENABLED") != "true":
        raise ApiError("service_paused")
    try:
        key = base64.b64decode(
            os.environ["ORFATE_LOCAL_PIECE_LOOKUP_KEY"], validate=True
        )
        if len(key) != 32:
            raise ValueError
    except (KeyError, ValueError) as error:
        raise ApiError("service_paused") from error
    return key


def piece_number(raw):
    value = re.sub(r"\s+", "", raw).translate(NUMBER_SEPARATORS)
    if not value.isascii():
        return None
    try:
        return NUMBER.validate_python(value.upper())
    except ValidationError:
        return None


def card_code(raw):
    normalized = normalize_code(raw) if CODE_INPUT.fullmatch(raw) else ""
    return format_code(normalized) if valid_code(normalized, 12) else None


def failed():
    return ApiError("verify_failed")


def encrypt_photo_grant(key, piece, card, photo, now):
    payload = PHOTO_FIELDS.pack(piece, card, photo, now + PHOTO_TTL)
    nonce = os.urandom(12)
    cipher = AESGCM(hmac.digest(key, PHOTO_SCOPE, "sha256"))
    encrypted = nonce + cipher.encrypt(nonce, payload, PHOTO_SCOPE)
    return base64.urlsafe_b64encode(encrypted).decode().rstrip("=")


def decode_photo_grant(key, token, now):
    try:
        encrypted = base64.b64decode(
            token + "=" * (-len(token) % 4), altchars=b"-_", validate=True
        )
        nonce, payload = encrypted[:12], encrypted[12:]
        cipher = AESGCM(hmac.digest(key, PHOTO_SCOPE, "sha256"))
        piece, card, photo, expires = PHOTO_FIELDS.unpack(
            cipher.decrypt(nonce, payload, PHOTO_SCOPE)
        )
        if expires <= now or expires > now + PHOTO_TTL:
            raise ValueError
    except (ValueError, InvalidTag, struct.error) as error:
        raise ApiError("not_found") from error
    return piece, card, photo


def active_card(db, number):
    return db.execute(
        "SELECT p.id AS piece_id, c.id AS card_id, c.code_hash "
        + ACTIVE_PIECE
        + " AND p.piece_no=%s",
        (number,),
    ).fetchone()


def resolve_match(db, key, number, code):
    found = active_card(db, number)
    given = piece_code_hash(key, code)
    stored = found["code_hash"] if found else None
    if stored is None or len(stored) != len(given):
        stored = hmac.digest(key, b"orfate:verify:missing-card", "sha256")
    matches = hmac.compare_digest(given, stored)
    if found is None or not matches:
        return None
    return db.execute(
        """
        SELECT p.id AS piece_id,c.id AS card_id,m.payload->>'title' AS title,
            (SELECT payload->>'source_url' FROM shopify_mirror_images
             WHERE payload->>'product_id'=pr.shopify_product_id ORDER BY id LIMIT 1) AS product_image,
            EXISTS (SELECT 1 FROM holdings h WHERE h.piece_id=p.id
                      AND h.ended_at IS NULL AND h.deleted_at IS NULL) AS held,
            (SELECT ph.id
        """
        + PHOTO_SCOPE_SQL
        + """
             ORDER BY ph.taken_at DESC,ph.id DESC LIMIT 1) AS photo_id
        FROM pieces p
        JOIN piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id
        JOIN products pr ON pr.id=p.product_id
        LEFT JOIN shopify_mirror_products m ON m.shopify_id=pr.shopify_product_id
        WHERE p.id=%s AND c.id=%s AND p.deleted_at IS NULL AND p.status<>'retired'
          AND c.status='active' AND c.deleted_at IS NULL AND c.code_hash=%s
        """,
        (found["piece_id"], found["card_id"], given),
    ).fetchone()


@router.post("/verify")
def verify_piece(request: Request, _identity: Identity, body: VerifyInput):
    key = ready()
    limits = VerifyLimits(key)
    if not limits.check_ip(request):
        limits.record("ip_limited")
        raise ApiError("rate_limited")
    number = piece_number(body.piece_no)
    if number is None:
        limits.record("failed")
        raise failed()
    if limits.locked(number):
        limits.record("locked")
        raise failed()
    code = card_code(body.random_code)
    result = None
    if code is not None:
        with connect() as db:
            result = resolve_match(db, key, number, code)
    accepted = limits.outcome(number, success=result is not None)
    if not accepted or result is None:
        limits.record("failed" if accepted else "locked")
        raise failed()
    limits.record("verified")
    token = (
        encrypt_photo_grant(
            key,
            result["piece_id"],
            result["card_id"],
            result["photo_id"],
            int(time.time()),
        )
        if result["photo_id"] is not None
        else None
    )
    return response(
        {
            "title": result["title"] or "Orfate piece",
            "product_image": image_url(result["product_image"]),
            "piece_photo": f"/apps/orfate/v1/verify/photo?ticket={token}"
            if token
            else None,
            "status": "already_held" if result["held"] else "claimable",
        }
    )


@router.get("/verify/photo")
def piece_photo(
    _identity: Identity, ticket: Annotated[str, Query(pattern=r"^[A-Za-z0-9_-]{80}$")]
):
    key = ready()
    piece, card, photo = decode_photo_grant(key, ticket, int(time.time()))
    with connect() as db:
        row = db.execute(
            """
            SELECT photo.object_path, photo.checksum
            FROM pieces p JOIN piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id
            JOIN LATERAL (
                SELECT f.object_path,f.checksum
            """
            + PHOTO_SCOPE_SQL
            + """
                AND ph.id=%s
            ) photo ON true
            WHERE p.id=%s AND c.id=%s AND p.deleted_at IS NULL AND p.status<>'retired'
              AND c.status='active' AND c.deleted_at IS NULL
            """,
            (photo, piece, card),
        ).fetchone()
    if row is None:
        raise ApiError("not_found")
    return Response(
        read_piece_photo(row["object_path"], row["checksum"]),
        media_type="image/jpeg",
        headers=MEDIA_HEADERS,
    )
