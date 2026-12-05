import json
from io import BytesIO

import httpx
import pytest
from PIL import Image

from app.catalog.media import (
    normalize_product_image,
    read_product_image,
    store_product_image,
)
from app.shopify.mutations import mutation
from app.shopify.product_sync import description_to_html, execute_product_upsert


def _sample_png(width: int = 32, height: int = 24, mode: str = "RGBA") -> bytes:
    buf = BytesIO()
    Image.new(
        mode, (width, height), (140, 120, 96, 255) if mode == "RGBA" else (140, 120, 96)
    ).save(buf, format="PNG")
    return buf.getvalue()


def test_normalize_store_and_read_product_image(tmp_path, monkeypatch):
    monkeypatch.delenv("ORFATE_INTAKE_MEDIA_BUCKET", raising=False)
    monkeypatch.delenv("ORFATE_SHOPIFY_MEDIA_BUCKET", raising=False)
    monkeypatch.setenv("ORFATE_CATALOG_MEDIA_DIR", str(tmp_path))

    normalized = normalize_product_image(_sample_png(3000, 1500, "RGBA"))
    with Image.open(BytesIO(normalized)) as img:
        assert img.format == "JPEG"
        assert img.mode == "RGB"
        assert max(img.size) <= 2400

    digest, key = store_product_image(normalized)
    assert len(digest) == 64
    assert key.startswith("catalog-uploads/")
    assert read_product_image(key) == normalized


def test_product_image_rejects_invalid_bytes_and_bad_keys():
    with pytest.raises(ValueError):
        normalize_product_image(b"")
    with pytest.raises(ValueError):
        normalize_product_image(b"not-an-image")
    with pytest.raises(ValueError):
        read_product_image("../secret.jpg")
    with pytest.raises(ValueError):
        read_product_image("intake/piece-photos/1.jpg")


def test_product_upsert_mutation_validation():
    query, variables, field = mutation(
        "product_upsert",
        {
            "target": "local:product:42",
            "product_id": 42,
            "title": "白月光石手串",
            "description": "天然原矿",
            "tags": ["月光石"],
            "media_ids": [1, 2],
            "variants": [],
        },
        "validation",
    )
    assert (query, variables, field) == ("", {}, "productUpsert")

    with pytest.raises(ValueError):
        mutation("product_upsert", {"target": "local:product:42"}, "validation")
    with pytest.raises(ValueError):
        mutation(
            "product_upsert",
            {
                "target": "local:product:42",
                "product_id": 0,
                "title": "x",
                "description": "",
                "tags": [],
                "media_ids": [],
                "variants": [],
            },
            "validation",
        )
    with pytest.raises(ValueError):
        mutation(
            "product_upsert",
            {
                "target": "local:product:42",
                "product_id": 42,
                "title": "x",
                "description": "",
                "tags": [],
                "media_ids": ["bad"],
                "variants": [],
            },
            "validation",
        )


def test_description_to_html_escapes_and_formats():
    assert description_to_html("") == ""
    assert (
        description_to_html("Line 1\nLine 2\n\n<b>Safe</b>")
        == "<p>Line 1<br>Line 2</p><p>&lt;b&gt;Safe&lt;/b&gt;</p>"
    )


class _FakeMappings:
    def __init__(self, rows):
        self._rows = rows

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return _FakeMappings(self._rows)


class _FakeConnection:
    def __init__(self, product, variants, media_rows):
        self.product = dict(product)
        self.variants = [dict(v) for v in variants]
        self.media_rows = [dict(m) for m in media_rows]
        self.updates = []
        self.expected = []

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        if "FROM products WHERE id=:id" in sql:
            return _FakeResult([self.product])
        if "FROM variants WHERE product_id=:id" in sql:
            return _FakeResult(self.variants)
        if "FROM media_files" in sql:
            wanted = set(params.get("ids") or [])
            return _FakeResult([m for m in self.media_rows if m["id"] in wanted])
        if "UPDATE products SET shopify_product_id" in sql:
            self.product["shopify_product_id"] = params["gid"]
            self.updates.append(("product_gid", params))
            return _FakeResult([])
        if "UPDATE variants" in sql:
            self.updates.append(("variant_gid", params))
            return _FakeResult([])
        if "UPDATE products SET display_cache" in sql:
            self.product["display_cache"] = json.loads(params["cache"])
            self.updates.append(("display_cache", self.product["display_cache"]))
            return _FakeResult([])
        if "INSERT INTO shopify_managed_values" in sql:
            self.expected.append(params)
            return _FakeResult([])
        raise AssertionError(f"Unexpected SQL: {sql}")


class _FakeShopifyClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def execute(self, query, variables=None, attempts=1):
        self.calls.append((query, variables))
        return self.responses.pop(0)


def test_execute_product_upsert_create_multivariant_with_media(tmp_path, monkeypatch):
    monkeypatch.delenv("ORFATE_INTAKE_MEDIA_BUCKET", raising=False)
    monkeypatch.delenv("ORFATE_SHOPIFY_MEDIA_BUCKET", raising=False)
    monkeypatch.setenv("ORFATE_CATALOG_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("ORFATE_SHOPIFY_LOCATION_ID", "gid://shopify/Location/99")

    img_bytes = normalize_product_image(_sample_png())
    _, key = store_product_image(img_bytes)

    conn = _FakeConnection(
        product={
            "id": 10,
            "product_code": "OF-P-TEST01",
            "shopify_product_id": None,
            "display_cache": {"pushed_media_ids": []},
        },
        variants=[
            {
                "id": 101,
                "sku": "SKU-8MM",
                "shopify_variant_id": None,
                "inventory_item_id": None,
                "price_minor": 18800,
                "currency": "USD",
                "available_quantity": 5,
            },
            {
                "id": 102,
                "sku": "SKU-10MM",
                "shopify_variant_id": None,
                "inventory_item_id": None,
                "price_minor": 22800,
                "currency": "USD",
                "available_quantity": 0,
            },
        ],
        media_rows=[{"id": 7, "object_path": key}],
    )

    client = _FakeShopifyClient(
        [
            {
                "stagedUploadsCreate": {
                    "stagedTargets": [
                        {
                            "url": "https://upload.example.test/stage",
                            "resourceUrl": "https://cdn.example.test/staged/7.jpg",
                            "parameters": [{"name": "key", "value": "tmp/7.jpg"}],
                        }
                    ],
                    "userErrors": [],
                }
            },
            {
                "productCreate": {
                    "product": {
                        "id": "gid://shopify/Product/7001",
                        "status": "DRAFT",
                        "title": "月光石手串",
                        "handle": "moonstone",
                        "variants": {
                            "nodes": [
                                {
                                    "id": "gid://shopify/ProductVariant/8001",
                                    "title": "8mm",
                                    "price": "0.00",
                                    "inventoryItem": {
                                        "id": "gid://shopify/InventoryItem/9001",
                                        "sku": "",
                                    },
                                }
                            ]
                        },
                    },
                    "userErrors": [],
                }
            },
            {
                "productVariantsBulkUpdate": {
                    "productVariants": [
                        {
                            "id": "gid://shopify/ProductVariant/8001",
                            "title": "8mm",
                            "price": "188.00",
                            "inventoryItem": {
                                "id": "gid://shopify/InventoryItem/9001",
                                "sku": "SKU-8MM",
                            },
                        }
                    ],
                    "userErrors": [],
                }
            },
            {
                "productVariantsBulkCreate": {
                    "productVariants": [
                        {
                            "id": "gid://shopify/ProductVariant/8002",
                            "title": "10mm",
                            "price": "228.00",
                            "inventoryItem": {
                                "id": "gid://shopify/InventoryItem/9002",
                                "sku": "SKU-10MM",
                            },
                        }
                    ],
                    "userErrors": [],
                }
            },
            {
                "inventoryAdjustQuantities": {
                    "inventoryAdjustmentGroup": {
                        "changes": [{"name": "available", "quantityAfterChange": 5}]
                    },
                    "userErrors": [],
                }
            },
        ]
    )

    mirrored = []
    monkeypatch.setattr(
        "app.shopify.product_sync.mirror_product",
        lambda c, cl, gid_val, images=False: mirrored.append((gid_val, images)),
    )

    uploads = []
    transport = httpx.MockTransport(
        lambda req: (uploads.append(str(req.url)), httpx.Response(201))[1]
    )
    with httpx.Client(transport=transport) as upload_http:
        result = execute_product_upsert(
            conn,
            client,
            {
                "target": "local:product:10",
                "product_id": 10,
                "title": "月光石手串",
                "description": "天然白月光石",
                "tags": ["月光石", "单圈"],
                "media_ids": [7],
                "variants": [
                    {"id": 101, "sku": "SKU-8MM", "title": "8mm"},
                    {"id": 102, "sku": "SKU-10MM", "title": "10mm"},
                ],
            },
            upload_http=upload_http,
        )

    assert result == {
        "shopify_product_id": "gid://shopify/Product/7001",
        "uploaded_media": 1,
    }
    assert uploads == ["https://upload.example.test/stage"]
    assert mirrored == [("gid://shopify/Product/7001", True)]
    assert conn.product["shopify_product_id"] == "gid://shopify/Product/7001"
    assert conn.product["display_cache"]["pushed_media_ids"] == [7]
    # Verify productVariantsBulkCreate only creates the 2nd variant with strategy=DEFAULT
    bulk_create_vars = client.calls[3][1]
    assert bulk_create_vars["strategy"] == "DEFAULT"
    assert len(bulk_create_vars["variants"]) == 1
    assert bulk_create_vars["variants"][0]["inventoryItem"]["sku"] == "SKU-10MM"


def test_execute_product_upsert_update_skips_already_pushed_media(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("ORFATE_INTAKE_MEDIA_BUCKET", raising=False)
    monkeypatch.delenv("ORFATE_SHOPIFY_MEDIA_BUCKET", raising=False)
    monkeypatch.setenv("ORFATE_CATALOG_MEDIA_DIR", str(tmp_path))

    img_bytes = normalize_product_image(_sample_png())
    _, key = store_product_image(img_bytes)

    conn = _FakeConnection(
        product={
            "id": 10,
            "product_code": "OF-P-TEST01",
            "shopify_product_id": "gid://shopify/Product/7001",
            "display_cache": {"pushed_media_ids": [7]},
        },
        variants=[],
        media_rows=[
            {"id": 7, "object_path": key},
            {"id": 8, "object_path": key},
        ],
    )
    client = _FakeShopifyClient(
        [
            {
                "stagedUploadsCreate": {
                    "stagedTargets": [
                        {
                            "url": "https://upload.example.test/stage2",
                            "resourceUrl": "https://cdn.example.test/staged/8.jpg",
                            "parameters": [],
                        }
                    ],
                    "userErrors": [],
                }
            },
            {
                "productUpdate": {
                    "product": {
                        "id": "gid://shopify/Product/7001",
                        "status": "DRAFT",
                        "title": "更新后标题",
                        "handle": "moonstone",
                    },
                    "userErrors": [],
                }
            },
            {
                "productCreateMedia": {
                    "media": [
                        {"id": "gid://shopify/MediaImage/55", "status": "UPLOADED"}
                    ],
                    "mediaUserErrors": [],
                }
            },
        ]
    )
    mirrored = []
    monkeypatch.setattr(
        "app.shopify.product_sync.mirror_product",
        lambda c, cl, gid_val, images=False: mirrored.append((gid_val, images)),
    )

    transport = httpx.MockTransport(lambda req: httpx.Response(201))
    with httpx.Client(transport=transport) as upload_http:
        result = execute_product_upsert(
            conn,
            client,
            {
                "target": "local:product:10",
                "product_id": 10,
                "title": "更新后标题",
                "description": "新简介",
                "tags": ["新品"],
                "media_ids": [7, 8],
            },
            upload_http=upload_http,
        )

    assert result == {
        "shopify_product_id": "gid://shopify/Product/7001",
        "uploaded_media": 1,
    }
    assert conn.product["display_cache"]["pushed_media_ids"] == [7, 8]
    assert mirrored == [("gid://shopify/Product/7001", True)]
