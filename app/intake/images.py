import hashlib
import os
from io import BytesIO
from pathlib import Path

import boto3
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.media import MAX_JPEG_BYTES


def jpeg_preview(content, *, dimensions=1600):
    if not content or len(content) > MAX_JPEG_BYTES:
        raise ValueError("Image size is invalid")
    try:
        with Image.open(BytesIO(content), formats=("JPEG", "PNG")) as img:
            if img.width * img.height > 16_000_000:
                raise ValueError("Image dimensions are too large")
            image = ImageOps.exif_transpose(img).convert("RGB")
            image.thumbnail((dimensions, dimensions))
            output = BytesIO()
            image.save(output, format="JPEG", quality=85)
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ValueError(
            "Only valid JPEG or PNG reference images are accepted"
        ) from error
    preview = output.getvalue()
    if len(preview) > MAX_JPEG_BYTES:
        raise ValueError("JPEG preview exceeds the size limit")
    return preview


def store_image(batch_no, file_no, image, *, piece_photo=False):
    digest = hashlib.sha256(image).hexdigest()
    path = (
        f"intake/piece-photos/{batch_no}/{file_no}.jpg"
        if piece_photo
        else f"intake/{batch_no}/{file_no}/{digest}.jpg"
    )
    bucket = os.environ.get("ORFATE_INTAKE_MEDIA_BUCKET")
    directory = os.environ.get("ORFATE_INTAKE_STAGING_DIR")
    if bucket:
        boto3.client("s3").put_object(
            Bucket=bucket,
            Key=path,
            Body=image,
            ContentType="image/jpeg",
        )
    elif directory:
        destination = Path(directory) / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(image)
    else:
        raise RuntimeError("Private intake image storage is not configured")
    return digest, path
