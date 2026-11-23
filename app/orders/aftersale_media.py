import base64
import binascii
import re
from datetime import timedelta
from io import BytesIO
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidTag
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.responses import Response

from app.core.errors import ApiError

IMAGE_LIMIT = 2 * 1024 * 1024
VIDEO_LIMIT = 12 * 1024 * 1024
TOTAL_LIMIT = 16 * 1024 * 1024
BODY_LIMIT = 4 * ((TOTAL_LIMIT + 2) // 3) + 20_000
MIME = ("image/jpeg", "image/png", "video/mp4")
MEDIA_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
BYTE_RANGE = re.compile(r"bytes=(\d{0,10})-(\d{0,10})\Z", re.ASCII)


def reply(mime, content, requested_range):
    headers = MEDIA_HEADERS | {"Accept-Ranges": "bytes"}
    match = BYTE_RANGE.fullmatch(requested_range) if requested_range else None
    if not match or not any(match.groups()):
        return Response(content, media_type=mime, headers=headers)
    first, last = match.groups()
    length = len(content)
    start = int(first) if first else max(0, length - int(last))
    end = min(int(last) + 1, length) if first and last else length
    if start >= end:
        return Response(
            status_code=416, headers=headers | {"Content-Range": f"bytes */{length}"}
        )
    return Response(
        content[start:end],
        status_code=206,
        media_type=mime,
        headers=headers | {"Content-Range": f"bytes {start}-{end - 1}/{length}"},
    )


def jpeg(raw, mime):
    try:
        with Image.open(BytesIO(raw)) as image:
            if (
                image.format != ("JPEG" if mime == "image/jpeg" else "PNG")
                or image.width * image.height > 12_000_000
            ):
                raise ValueError
            preview = ImageOps.exif_transpose(image).convert("RGB")
            preview.thumbnail((1600, 1600))
            output = BytesIO()
            preview.save(output, format="JPEG", quality=86)
            if output.tell() > IMAGE_LIMIT:
                raise ValueError
            return output.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as error:
        raise ApiError("aftersale_evidence_invalid") from error


def valid_mp4(raw):
    offset = 0
    types = set()
    while offset < len(raw):
        header = raw[offset : offset + 8]
        if len(header) != 8:
            return False
        size = int.from_bytes(header[:4], "big")
        kind = header[4:]
        if size < 8 or offset + size > len(raw):
            return False
        if offset == 0 and (kind != b"ftyp" or size < 16):
            return False
        if size > 8:
            types.add(kind)
        offset += size
    return {b"ftyp", b"moov", b"mdat"} <= types


def validate(files):
    prepared = []
    total = 0
    for file in files:
        try:
            raw = base64.b64decode(file.content, validate=True)
        except (ValueError, binascii.Error) as error:
            raise ApiError("aftersale_evidence_invalid") from error
        limit = VIDEO_LIMIT if file.mime == "video/mp4" else IMAGE_LIMIT
        total += len(raw)
        if not raw or len(raw) > limit or total > TOTAL_LIMIT:
            raise ApiError("aftersale_evidence_invalid")
        if file.mime == "video/mp4":
            if not valid_mp4(raw):
                raise ApiError("aftersale_evidence_invalid")
            prepared.append(("video/mp4", raw))
        else:
            prepared.append(("image/jpeg", jpeg(raw, file.mime)))
    return prepared


def save(db, crypto, case, files, expires):
    for mime, content in files:
        key = uuid4()
        encrypted = crypto.envelope.encrypt(
            "aftersale", "aftersale_evidence", "content", key, content
        )
        db.execute(
            "INSERT INTO aftersale_evidence(id,case_id,mime,content,expires_at) VALUES (%s,%s,%s,%s,%s)",
            (key, case, mime, encrypted, expires),
        )


def grants(db, crypto, case, actor, scope, now):
    rows = db.execute(
        "SELECT id,mime FROM aftersale_evidence WHERE case_id=%s AND expires_at>%s ORDER BY id",
        (case, now),
    ).fetchall()
    expires = int((now + timedelta(minutes=15)).timestamp())
    return [
        {
            "mime": row["mime"],
            "ticket": base64.urlsafe_b64encode(
                crypto.encrypt(
                    "aftersale",
                    "aftersale_evidence",
                    "ticket",
                    f"{scope}:{actor}",
                    [str(row["id"]), expires],
                )
            )
            .decode()
            .rstrip("="),
        }
        for row in rows
    ]


def read(db, crypto, ticket, actor, scope, now):
    try:
        encrypted = base64.b64decode(
            ticket + "=" * (-len(ticket) % 4), altchars=b"-_", validate=True
        )
        key, until = crypto.decrypt(
            "aftersale", "aftersale_evidence", "ticket", f"{scope}:{actor}", encrypted
        )
        if not isinstance(until, int) or until <= now.timestamp():
            raise ValueError
        file = UUID(key)
    except (InvalidTag, ValueError, TypeError, KeyError, binascii.Error) as error:
        raise ApiError("not_found") from error
    row = db.execute(
        """
        SELECT e.mime,e.content FROM aftersale_evidence e JOIN aftersales a ON a.id=e.case_id
        JOIN order_items i ON i.id=a.order_item_id JOIN orders o ON o.id=i.order_id
        WHERE e.id=%s AND e.expires_at>%s AND a.local_case AND a.deleted_at IS NULL
            AND o.deleted_at IS NULL AND (%s='staff' OR o.customer_id=%s)
        """,
        (file, now, scope, actor),
    ).fetchone()
    if not row:
        raise ApiError("not_found")
    return row["mime"], crypto.envelope.decrypt(
        "aftersale", "aftersale_evidence", "content", file, row["content"]
    )
