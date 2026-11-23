import hashlib
import os
import re
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.errors import ApiError
from app.core.media import MAX_JPEG_BYTES

UUID_PATH = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
PIECE_PATH = re.compile(rf"intake/piece-photos/{UUID_PATH}/{UUID_PATH}\.jpg")
RETAINED_PHOTOS = """
    FROM piece_photos ph JOIN media_files m ON m.id=ph.file_id
    WHERE ph.deleted_at IS NULL AND m.deleted_at IS NULL
      AND m.type='piece_photo' AND m.visibility='private' AND m.record_type='piece'
      AND m.record_id=ph.piece_id AND (m.retain_until IS NULL OR m.retain_until>now())
"""


def read_piece_photo(path, checksum):
    if not PIECE_PATH.fullmatch(path):
        raise ApiError("not_found")
    bucket = os.environ.get("ORFATE_INTAKE_MEDIA_BUCKET")
    directory = os.environ.get("ORFATE_INTAKE_STAGING_DIR")
    try:
        if bucket:
            result = boto3.client("s3").get_object(Bucket=bucket, Key=path)
            with result["Body"] as body:
                content = body.read(MAX_JPEG_BYTES + 1)
        elif directory:
            root = Path(directory).resolve()
            source = (root / path).resolve()
            if not source.is_relative_to(root):
                raise ApiError("not_found")
            with source.open("rb") as file:
                content = file.read(MAX_JPEG_BYTES + 1)
        else:
            raise ApiError("service_paused")
    except FileNotFoundError as error:
        raise ApiError("not_found") from error
    except ClientError as error:
        if error.response["Error"]["Code"] in {"404", "NotFound", "NoSuchKey"}:
            raise ApiError("not_found") from error
        raise ApiError("service_paused") from error
    except (OSError, BotoCoreError) as error:
        raise ApiError("service_paused") from error
    if (
        not content
        or len(content) > MAX_JPEG_BYTES
        or hashlib.sha256(content).hexdigest() != checksum
    ):
        raise ApiError("service_paused")
    return content
