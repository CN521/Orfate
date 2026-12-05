"""Validated product image storage for Orfate Admin catalog uploads."""

import hashlib
import os
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import boto3
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PRODUCT_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PRODUCT_IMAGE_PIXELS = 25_000_000
MAX_PRODUCT_IMAGE_DIM = 2400
PREFIX = "catalog-uploads/"


def normalize_product_image(raw: bytes) -> bytes:
    if not raw or len(raw) > MAX_PRODUCT_IMAGE_BYTES:
        raise ValueError("图片大小须在 1 字节至 8 MiB 之间。")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as img:
            if img.width * img.height > MAX_PRODUCT_IMAGE_PIXELS:
                raise ValueError("图片分辨率过高，请压缩后再上传。")
            converted = ImageOps.exif_transpose(img).convert("RGB")
            converted.thumbnail((MAX_PRODUCT_IMAGE_DIM, MAX_PRODUCT_IMAGE_DIM))
            output = BytesIO()
            converted.save(output, format="JPEG", quality=90, optimize=True)
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ValueError("仅支持有效的 JPG、PNG 或 WebP 图片。") from error
    result = output.getvalue()
    if not result or len(result) > MAX_PRODUCT_IMAGE_BYTES:
        raise ValueError("图片处理后超出大小限制。")
    return result


def _bucket() -> str:
    return (
        os.environ.get("ORFATE_INTAKE_MEDIA_BUCKET")
        or os.environ.get("ORFATE_SHOPIFY_MEDIA_BUCKET")
        or ""
    ).strip()


def _local_dir() -> Path:
    configured = (
        os.environ.get("ORFATE_CATALOG_MEDIA_DIR")
        or os.environ.get("ORFATE_INTAKE_STAGING_DIR")
        or ""
    ).strip()
    if configured:
        return Path(configured).resolve()
    return (Path(__file__).resolve().parents[2] / "intake" / "workspace").resolve()


def _safe_key(object_path: str) -> str:
    if (
        not object_path
        or not object_path.startswith(PREFIX)
        or ".." in object_path
        or "\\" in object_path
    ):
        raise ValueError("非法的商品图片路径。")
    return object_path


def store_product_image(image_bytes: bytes) -> tuple[str, str]:
    digest = hashlib.sha256(image_bytes).hexdigest()
    key = f"{PREFIX}{uuid4().hex}.jpg"
    bucket = _bucket()
    if bucket:
        boto3.client("s3").put_object(
            Bucket=bucket,
            Key=key,
            Body=image_bytes,
            ContentType="image/jpeg",
        )
    else:
        destination = (_local_dir() / key).resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(image_bytes)
    return digest, key


def read_product_image(object_path: str) -> bytes:
    key = _safe_key(object_path)
    bucket = _bucket()
    if bucket:
        response = boto3.client("s3").get_object(Bucket=bucket, Key=key)
        return response["Body"].read()
    source = (_local_dir() / key).resolve()
    if not source.is_file():
        raise FileNotFoundError(key)
    return source.read_bytes()
