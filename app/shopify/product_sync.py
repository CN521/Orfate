"""Create or update Shopify products, variants, and staged media from Orfate Admin."""

import html
import json
import os
from uuid import NAMESPACE_URL, uuid5

import httpx
from sqlalchemy import text

from app.catalog.media import read_product_image
from app.shopify.client import ShopifyError
from app.shopify.mirror import mirror_product
from app.shopify.mutations import execute_mutation, gid, money
from app.shopify.outbox import set_expected

STAGED_UPLOADS_CREATE = """mutation StagedUploads($input: [StagedUploadInput!]!) {
  stagedUploadsCreate(input: $input) {
    stagedTargets { url resourceUrl parameters { name value } }
    userErrors { field message }
  }
}"""

PRODUCT_CREATE = """mutation ProductCreate($product: ProductCreateInput!, $media: [CreateMediaInput!]) {
  productCreate(product: $product, media: $media) {
    product {
      id status title handle
      variants(first: 100) {
        nodes { id title price inventoryItem { id sku } }
      }
    }
    userErrors { field message }
  }
}"""

PRODUCT_CONTENT_UPDATE = """mutation ProductContentUpdate($product: ProductUpdateInput!) {
  productUpdate(product: $product) {
    product { id status title handle }
    userErrors { field message }
  }
}"""

PRODUCT_CREATE_MEDIA = """mutation ProductCreateMedia($productId: ID!, $media: [CreateMediaInput!]!) {
  productCreateMedia(productId: $productId, media: $media) {
    media { ... on MediaImage { id status } }
    mediaUserErrors { field message }
  }
}"""

VARIANTS_BULK_UPDATE = """mutation VariantsBulkUpdate($productId: ID!, $variants: [ProductVariantsBulkInput!]!) {
  productVariantsBulkUpdate(productId: $productId, variants: $variants) {
    productVariants { id title price inventoryItem { id sku } }
    userErrors { code field message }
  }
}"""

VARIANTS_BULK_CREATE = """mutation VariantsBulkCreate(
  $productId: ID!,
  $variants: [ProductVariantsBulkInput!]!,
  $strategy: ProductVariantsBulkCreateStrategy
) {
  productVariantsBulkCreate(productId: $productId, variants: $variants, strategy: $strategy) {
    productVariants { id title price inventoryItem { id sku } }
    userErrors { code field message }
  }
}"""


def description_to_html(text_value: str) -> str:
    cleaned = (text_value or "").strip()
    if not cleaned:
        return ""
    paragraphs = [
        f"<p>{html.escape(part).replace(chr(10), '<br>')}</p>"
        for part in cleaned.split("\n\n")
        if part.strip()
    ]
    return "".join(paragraphs)


def _upload_staged_image(
    client, filename: str, image_bytes: bytes, *, upload_http=None
) -> str:
    staged = client.execute(
        STAGED_UPLOADS_CREATE,
        {
            "input": [
                {
                    "filename": filename,
                    "mimeType": "image/jpeg",
                    "httpMethod": "POST",
                    "resource": "IMAGE",
                    "fileSize": str(len(image_bytes)),
                }
            ]
        },
        attempts=1,
    ).get("stagedUploadsCreate")
    if not isinstance(staged, dict) or staged.get("userErrors"):
        raise ShopifyError("shopify_media_stage_rejected")
    targets = staged.get("stagedTargets") or []
    if not targets:
        raise ShopifyError("shopify_media_stage_empty", retryable=True)
    target = targets[0]
    url = target["url"]
    resource_url = target["resourceUrl"]
    params = {p["name"]: p["value"] for p in target.get("parameters") or []}
    if upload_http is not None:
        response = upload_http.post(
            url,
            data=params,
            files={"file": (filename, image_bytes, "image/jpeg")},
        )
    else:
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as http:
            response = http.post(
                url,
                data=params,
                files={"file": (filename, image_bytes, "image/jpeg")},
            )
    if response.status_code not in (200, 201, 204):
        raise ShopifyError(
            "shopify_media_upload_failed",
            retryable=response.status_code >= 500 or response.status_code == 429,
        )
    return resource_url


def _stage_media_files(connection, client, media_ids, title, *, upload_http=None):
    if not media_ids:
        return [], []
    rows = (
        connection.execute(
            text("""
            SELECT id, object_path FROM media_files
            WHERE id = ANY(:ids) AND type='product_image' AND deleted_at IS NULL
            ORDER BY id
        """),
            {"ids": list(media_ids)},
        )
        .mappings()
        .all()
    )
    media_inputs = []
    uploaded_ids = []
    for row in rows:
        try:
            raw = read_product_image(row["object_path"])
        except FileNotFoundError as error:
            raise ShopifyError("shopify_media_missing") from error
        filename = f"orfate-product-{row['id']}.jpg"
        resource_url = _upload_staged_image(
            client, filename, raw, upload_http=upload_http
        )
        media_inputs.append(
            {
                "originalSource": resource_url,
                "mediaContentType": "IMAGE",
                "alt": (title or "Orfate")[:250],
            }
        )
        uploaded_ids.append(row["id"])
    return media_inputs, uploaded_ids


def execute_product_upsert(connection, client, payload, *, upload_http=None):
    product_id = int(payload["product_id"])
    product = (
        connection.execute(
            text("""
            SELECT id, product_code, shopify_product_id, display_cache
            FROM products WHERE id=:id AND deleted_at IS NULL FOR UPDATE
        """),
            {"id": product_id},
        )
        .mappings()
        .first()
    )
    if product is None:
        raise ShopifyError("shopify_product_missing")

    variants = (
        connection.execute(
            text("""
            SELECT id, sku, shopify_variant_id, inventory_item_id, price_minor, currency, available_quantity
            FROM variants WHERE product_id=:id AND deleted_at IS NULL ORDER BY id FOR UPDATE
        """),
            {"id": product_id},
        )
        .mappings()
        .all()
    )
    cache = dict(product["display_cache"] or {})
    title = (
        payload.get("title") or cache.get("title") or product["product_code"]
    ).strip()
    description_html = description_to_html(
        payload.get("description")
        if payload.get("description") is not None
        else cache.get("description", "")
    )
    tags = [str(tag).strip() for tag in (payload.get("tags") or []) if str(tag).strip()]
    already_pushed = set(cache.get("pushed_media_ids") or [])
    requested_media = [
        int(mid)
        for mid in (payload.get("media_ids") or [])
        if int(mid) not in already_pushed
    ]
    media_inputs, uploaded_ids = _stage_media_files(
        connection, client, requested_media, title, upload_http=upload_http
    )

    remote_id = product["shopify_product_id"]
    variant_titles = {
        int(item["id"]): (item.get("title") or item.get("sku") or "Default").strip()
        for item in (payload.get("variants") or [])
        if item.get("id")
    }

    if not remote_id:
        create_input = {
            "title": title,
            "descriptionHtml": description_html,
            "status": "DRAFT",
            "tags": tags,
            "metafields": [
                {
                    "namespace": "orfate",
                    "key": "product_code",
                    "type": "single_line_text_field",
                    "value": product["product_code"],
                }
            ],
        }
        if len(variants) > 1:
            option_values = []
            seen_names = set()
            for idx, v in enumerate(variants, 1):
                name = variant_titles.get(v["id"]) or v["sku"] or f"Option {idx}"
                if name in seen_names:
                    name = f"{name} #{idx}"
                seen_names.add(name)
                variant_titles[v["id"]] = name
                option_values.append({"name": name})
            create_input["productOptions"] = [
                {"name": "Style", "values": option_values}
            ]

        created = client.execute(
            PRODUCT_CREATE,
            {"product": create_input, "media": media_inputs or None},
            attempts=1,
        ).get("productCreate")
        if not isinstance(created, dict) or created.get("userErrors"):
            raise ShopifyError("shopify_product_create_rejected")
        remote_product = created.get("product")
        if not isinstance(remote_product, dict) or not remote_product.get("id"):
            raise ShopifyError("shopify_product_create_response", retryable=True)
        remote_id = gid(remote_product["id"], "Product")
        connection.execute(
            text(
                "UPDATE products SET shopify_product_id=:gid, updated_at=now() WHERE id=:id"
            ),
            {"gid": remote_id, "id": product_id},
        )
        set_expected(connection, remote_id, "status", "DRAFT", written=True)

        remote_variants = (remote_product.get("variants") or {}).get("nodes") or []
        linked_variants = []
        if variants and remote_variants:
            local_v = variants[0]
            default_vgid = gid(remote_variants[0]["id"], "ProductVariant")
            price_str = money(f"{local_v['price_minor'] / 100:.2f}")
            updated = client.execute(
                VARIANTS_BULK_UPDATE,
                {
                    "productId": remote_id,
                    "variants": [
                        {
                            "id": default_vgid,
                            "price": price_str,
                            "inventoryItem": {"sku": local_v["sku"], "tracked": True},
                        }
                    ],
                },
                attempts=1,
            ).get("productVariantsBulkUpdate")
            if not isinstance(updated, dict) or updated.get("userErrors"):
                raise ShopifyError("shopify_variant_update_rejected")
            nodes = updated.get("productVariants") or []
            node = nodes[0] if nodes else remote_variants[0]
            vgid = gid(node["id"], "ProductVariant")
            igid = gid(node["inventoryItem"]["id"], "InventoryItem")
            linked_variants.append((local_v, vgid, igid, price_str))

        remaining_variants = variants[1:] if remote_variants else variants
        if remaining_variants:
            bulk_inputs = []
            for v in remaining_variants:
                price_str = money(f"{v['price_minor'] / 100:.2f}")
                bulk_inputs.append(
                    {
                        "price": price_str,
                        "optionValues": [
                            {"optionName": "Style", "name": variant_titles[v["id"]]}
                        ],
                        "inventoryItem": {"sku": v["sku"], "tracked": True},
                    }
                )
            strategy = "DEFAULT" if remote_variants else "REMOVE_STANDALONE_VARIANT"
            created_variants = client.execute(
                VARIANTS_BULK_CREATE,
                {
                    "productId": remote_id,
                    "variants": bulk_inputs,
                    "strategy": strategy,
                },
                attempts=1,
            ).get("productVariantsBulkCreate")
            if not isinstance(created_variants, dict) or created_variants.get(
                "userErrors"
            ):
                raise ShopifyError("shopify_variant_create_rejected")
            by_sku = {
                (node.get("inventoryItem") or {}).get("sku"): node
                for node in (created_variants.get("productVariants") or [])
            }
            for v in remaining_variants:
                node = by_sku.get(v["sku"])
                if not node:
                    raise ShopifyError("shopify_variant_link_missing", retryable=True)
                vgid = gid(node["id"], "ProductVariant")
                igid = gid(node["inventoryItem"]["id"], "InventoryItem")
                price_str = money(f"{v['price_minor'] / 100:.2f}")
                linked_variants.append((v, vgid, igid, price_str))

        location_id = os.environ.get("ORFATE_SHOPIFY_LOCATION_ID", "").strip()
        for local_v, vgid, igid, price_str in linked_variants:
            connection.execute(
                text("""
                UPDATE variants
                SET shopify_variant_id=:vgid, inventory_item_id=:igid, updated_at=now()
                WHERE id=:id
            """),
                {"vgid": vgid, "igid": igid, "id": local_v["id"]},
            )
            set_expected(connection, vgid, "price", price_str, written=True)
            if location_id and (local_v["available_quantity"] or 0) > 0:
                key = str(
                    uuid5(NAMESPACE_URL, f"orfate-init-stock:{igid}:{location_id}")
                )
                execute_mutation(
                    client,
                    "inventory_adjust",
                    {
                        "target": igid,
                        "location": location_id,
                        "value": int(local_v["available_quantity"]),
                    },
                    key,
                )
                set_expected(
                    connection,
                    igid,
                    "inventory:" + location_id,
                    int(local_v["available_quantity"]),
                    written=True,
                )
    else:
        remote_id = gid(remote_id, "Product")
        updated = client.execute(
            PRODUCT_CONTENT_UPDATE,
            {
                "product": {
                    "id": remote_id,
                    "title": title,
                    "descriptionHtml": description_html,
                    "tags": tags,
                }
            },
            attempts=1,
        ).get("productUpdate")
        if not isinstance(updated, dict) or updated.get("userErrors"):
            raise ShopifyError("shopify_product_update_rejected")
        if media_inputs:
            attached = client.execute(
                PRODUCT_CREATE_MEDIA,
                {"productId": remote_id, "media": media_inputs},
                attempts=1,
            ).get("productCreateMedia")
            if not isinstance(attached, dict) or attached.get("mediaUserErrors"):
                raise ShopifyError("shopify_media_attach_rejected")

    cache["pushed_media_ids"] = sorted(already_pushed | set(uploaded_ids))
    connection.execute(
        text(
            "UPDATE products SET display_cache=CAST(:cache AS jsonb), updated_at=now() WHERE id=:id"
        ),
        {"cache": json.dumps(cache, ensure_ascii=False), "id": product_id},
    )
    try:
        mirror_product(connection, client, remote_id, images=True)
    except ShopifyError as error:
        if error.code != "shopify_image_origin":
            raise
        mirror_product(connection, client, remote_id, images=False)
    return {"shopify_product_id": remote_id, "uploaded_media": len(uploaded_ids)}
