import base64
import hashlib
import json
import os
from decimal import Decimal
from functools import cache
from urllib.parse import urlsplit

import boto3
import httpx
from sqlalchemy import text

from app.admin.runtime import KmsMaster, RuntimeKeys
from app.core.crypto import Envelope
from app.core.trace import append_event
from app.shopify.client import ShopifyError, configured_client
from app.shopify.mutations import SELLABLE_STATUSES, gid, money
from app.shopify.outbox import advisory, alert, enqueue, set_expected
from app.shopify.topics import COMPLIANCE_TOPICS, CUSTOMERS_REDACT, EMAIL_CONSENT

PRODUCT = """query ProductMirror($id: ID!) {
 shop { currencyCode }
 product(id:$id) { id title handle descriptionHtml status updatedAt tags
   metafield(namespace:"orfate",key:"product_code") { value } }
}"""
VARIANTS = """query VariantMirror($id: ID!,$after: String) {
 product(id:$id) { variants(first:100,after:$after) {
   nodes { id title price inventoryItem { id sku } selectedOptions {name value} }
   pageInfo {hasNextPage endCursor}
 } }
}"""
MEDIA = """query MediaMirror($id: ID!,$after: String) {
 product(id:$id) { media(first:50,after:$after) {
   nodes { ... on MediaImage {id alt updatedAt image {url width height} originalSource {url}} }
   pageInfo {hasNextPage endCursor}
 } }
}"""
INVENTORY = """query InventoryMirror($id: ID!,$after: String) {
 inventoryItem(id:$id) { id inventoryLevels(first:50,after:$after) {
   nodes { location {id} quantities(names:["available"]) {name quantity} }
   pageInfo {hasNextPage endCursor}
 } }
}"""
CUSTOMER = """query CustomerMirror($id: ID!) {
 customer(id:$id) { id updatedAt
   defaultEmailAddress {emailAddress marketingState marketingOptInLevel}
   metafield(namespace:"orfate",key:"customer_id") { value } }
}"""
DISCOUNT = """query DiscountMirror($id: ID!) {
 discountNode(id:$id) {id discount { __typename
   ... on DiscountAutomaticBasic {title status startsAt endsAt summary}
   ... on DiscountAutomaticBxgy {title status startsAt endsAt summary}
   ... on DiscountAutomaticFreeShipping {title status startsAt endsAt summary}
   ... on DiscountAutomaticApp {title status startsAt endsAt}
   ... on DiscountCodeBasic {title status startsAt endsAt summary}
   ... on DiscountCodeBxgy {title status startsAt endsAt summary}
   ... on DiscountCodeFreeShipping {title status startsAt endsAt summary}
   ... on DiscountCodeApp {title status startsAt endsAt}
 } }
}"""
LIST = {
    "products": """query ListProducts($after:String,$filter:String) {
      products(first:100,after:$after,query:$filter) { nodes {id} pageInfo {hasNextPage endCursor} }
    }""",
    "customers": """query ListCustomers($after:String,$filter:String) {
      customers(first:100,after:$after,query:$filter) { nodes {id} pageInfo {hasNextPage endCursor} }
    }""",
    "discountNodes": """query ListDiscounts($after:String,$filter:String) {
      discountNodes(first:100,after:$after,query:$filter) { nodes {id} pageInfo {hasNextPage endCursor} }
    }""",
}


def pages(client, query, variables, *keys, attempts=None):
    cursor = None
    while True:
        options = {} if attempts is None else {"attempts": attempts}
        value = client.execute(query, variables | {"after": cursor}, **options)
        for key in keys:
            value = value.get(key) if value is not None else None
        if value is None:
            return
        yield from value["nodes"]
        page = value["pageInfo"]
        if not page["hasNextPage"]:
            return
        next_cursor = page["endCursor"]
        if not next_cursor or next_cursor == cursor:
            raise ShopifyError("shopify_invalid_cursor")
        cursor = next_cursor


def mirror_json(connection, table, resource, data, *, simple=False):
    # All table names come from the adapter's fixed dispatch.
    metadata = "" if simple else ",updated_at=now(),version=" + table + ".version+1"
    connection.execute(
        text(f"""
        INSERT INTO {table}(shopify_id,payload,fetched_at) VALUES (:id,CAST(:payload AS jsonb),now())
        ON CONFLICT(shopify_id) DO UPDATE SET payload=excluded.payload,fetched_at=now(){metadata}
    """),
        {"id": resource, "payload": json.dumps(data, allow_nan=False)},
    )


def observe(connection, resource, field, current, *, external_if_new=False):
    row = (
        connection.execute(
            text("""
        SELECT expected,written_at > now()-interval '2 minutes' AS propagating
        FROM shopify_managed_values WHERE resource_gid=:id AND field=:field FOR UPDATE
    """),
            {"id": resource, "field": field},
        )
        .mappings()
        .first()
    )
    if row is None and not external_if_new:
        connection.execute(
            text("""
            INSERT INTO shopify_managed_values(resource_gid,field,expected)
            VALUES (:id,:field,CAST(:value AS jsonb)) ON CONFLICT DO NOTHING
        """),
            {"id": resource, "field": field, "value": json.dumps(current)},
        )
        return
    expected = row["expected"] if row else None
    disabled = (
        field == "discount"
        and expected == {"disabled": True}
        and (current.get("deleted") or current.get("status") == "EXPIRED")
    )
    if row and row["propagating"]:
        return
    if disabled:
        current = expected
    record_difference(connection, resource, field, expected, current)


def record_difference(connection, resource, field, expected, current):
    if expected == current:
        resolved = (
            connection.execute(
                text("""
            UPDATE shopify_drift SET status='superseded',resolved_at=now()
            WHERE resource_gid=:id AND field=:field AND status='open' RETURNING id
            """),
                {"id": resource, "field": field},
            )
            .scalars()
            .all()
        )
        for drift in resolved:
            append_event(
                connection,
                "unknown",
                None,
                "shopify.drift.superseded",
                source="unknown",
                documents=[("drift", drift)],
                objects=[("shopify_drift", drift, None, None)],
            )
        return
    drift = connection.execute(
        text("""
        INSERT INTO shopify_drift(resource_gid,field,expected,observed)
        VALUES (:id,:field,CAST(:expected AS jsonb),CAST(:observed AS jsonb))
        ON CONFLICT(resource_gid,field) WHERE status='open' DO NOTHING RETURNING id
        """),
        {
            "id": resource,
            "field": field,
            "expected": json.dumps(expected),
            "observed": json.dumps(current),
        },
    ).scalar_one_or_none()
    if drift:
        append_event(
            connection,
            "unknown",
            None,
            "shopify.drift",
            source="unknown",
            documents=[("drift", drift)],
            objects=[("shopify_drift", drift, None, None)],
        )
        alert(
            connection,
            "shopify_drift",
            f"Shopify field discrepancy #{drift} ({field.split(':', 1)[0]}).",
        )
    else:
        changed = (
            connection.execute(
                text("""
            UPDATE shopify_drift SET expected=CAST(:expected AS jsonb),observed=CAST(:value AS jsonb)
            WHERE resource_gid=:id AND field=:field AND status='open'
              AND (expected IS DISTINCT FROM CAST(:expected AS jsonb) OR observed IS DISTINCT FROM CAST(:value AS jsonb))
            RETURNING id
            """),
                {
                    "id": resource,
                    "field": field,
                    "expected": json.dumps(expected),
                    "value": json.dumps(current),
                },
            )
            .scalars()
            .all()
        )
        for updated in changed:
            append_event(
                connection,
                "unknown",
                None,
                "shopify.drift.changed",
                source="unknown",
                documents=[("drift", updated)],
                objects=[("shopify_drift", updated, None, None)],
            )


def normalize_id(resource):
    return resource.rsplit("/", 1)[-1]


def product_record(connection, product):
    remote = product["id"]
    number = normalize_id(remote)
    meta_code = ((product.get("metafield") or {}).get("value") or "").strip()
    if meta_code:
        linked = (
            connection.execute(
                text("""
            UPDATE products
            SET shopify_product_id=:id, updated_at=now()
            WHERE product_code=:code AND shopify_product_id IS NULL AND deleted_at IS NULL
            RETURNING id,product_code,deleted_at,attributeless,composition_id
        """),
                {"id": remote, "code": meta_code},
            )
            .mappings()
            .first()
        )
        if linked:
            return linked, False
    created = (
        connection.execute(
            text("""
        INSERT INTO products(product_code,shopify_product_id,attributeless,published)
        VALUES (:code,:id,false,false) ON CONFLICT(shopify_product_id) DO NOTHING
        RETURNING id,product_code,attributeless,composition_id
    """),
            {"code": meta_code or f"OF-P{number}", "id": remote},
        )
        .mappings()
        .first()
    )
    if created:
        return created, True
    local = (
        connection.execute(
            text("""
        SELECT id,product_code,deleted_at,attributeless,composition_id FROM products WHERE shopify_product_id=:id
    """),
            {"id": remote},
        )
        .mappings()
        .one()
    )
    return local, False


def mirror_product(connection, client, resource, *, images=False, collected=None):
    data = client.execute(PRODUCT, {"id": resource})
    product = data["product"]
    if product is None:
        mirror_json(
            connection,
            "shopify_mirror_products",
            resource,
            {"id": resource, "deleted": True},
        )
        return 1
    currency = data["shop"]["currencyCode"]
    variants = list(pages(client, VARIANTS, {"id": resource}, "product", "variants"))
    media = list(pages(client, MEDIA, {"id": resource}, "product", "media"))
    mirror_json(connection, "shopify_mirror_products", resource, product)
    local, is_new = product_record(connection, product)
    if not is_new and local["deleted_at"] is not None:
        return 1
    steps = []
    if is_new:
        set_expected(connection, resource, "status", "DRAFT", written=True)
    else:
        observe(connection, resource, "status", product["status"])
    if product["status"] in SELLABLE_STATUSES and not (
        local["attributeless"] or local["composition_id"]
    ):
        steps.append(("product_status", {"target": resource, "value": "DRAFT"}))
    if publication := os.environ.get("ORFATE_SHOPIFY_PUBLICATION_ID"):
        gid(publication, "Publication")
        published = client.execute(
            """query ChannelMirror($id:ID!, $publication:ID!) {
            product(id:$id) { publishedOnPublication(publicationId:$publication) }
        }""",
            {"id": resource, "publication": publication},
        )["product"]
        if published is not None:
            observe(
                connection,
                resource,
                "publication:" + publication,
                published["publishedOnPublication"],
            )
    if (product.get("metafield") or {}).get("value") != local["product_code"]:
        steps.append(
            ("product_code", {"target": resource, "value": local["product_code"]})
        )
    for variant in variants:
        sku = mirror_variant(connection, local["id"], resource, variant, currency)
        if sku and variant["inventoryItem"].get("sku") != sku:
            steps.append(
                (
                    "variant_sku",
                    {"target": variant["id"], "product": resource, "value": sku},
                )
            )
    steps = [
        (action, values)
        for action, values in steps
        if not connection.scalar(
            text("""
        SELECT EXISTS (
            SELECT 1 FROM shopify_outbox WHERE status='pending' AND action=:action AND payload=CAST(:payload AS jsonb)
        )
    """),
            {"action": action, "payload": json.dumps(values)},
        )
    ]
    if steps:
        # The baseline includes the remote version so later corrections get a new idempotency key.
        fingerprint = hashlib.sha256(
            json.dumps([product["updatedAt"], steps], sort_keys=True).encode()
        ).hexdigest()
        if collected is None:
            enqueue(connection, f"mirror-{fingerprint}", steps)
        else:
            collected.extend(steps)
    for image in media:
        if image.get("id"):
            mirror_image(connection, image, resource, download=images)
    return 1 + len(variants) + len(media)


def mirror_variant(connection, product_id, product_gid, variant, currency):
    variant_id, item = variant["id"], variant["inventoryItem"]
    advisory(connection, f"shopify-sync:{variant_id}")
    mirror_json(
        connection,
        "shopify_mirror_variants",
        variant_id,
        variant | {"product_id": product_gid},
    )
    price = money(variant["price"])
    if currency != "USD":
        raise ShopifyError("shopify_unsupported_currency")
    value = Decimal(price) * 100
    if value != value.to_integral_value():
        raise ShopifyError("shopify_invalid_price_precision")
    local = connection.execute(
        text("""
        INSERT INTO variants (sku,product_id,shopify_variant_id,inventory_item_id,price_minor,currency)
        VALUES (:sku,:product,:variant,:item,:price,:currency)
        ON CONFLICT(shopify_variant_id) DO UPDATE SET
            inventory_item_id=excluded.inventory_item_id, updated_at=now(),version=variants.version+1
            WHERE variants.inventory_item_id IS DISTINCT FROM excluded.inventory_item_id AND variants.deleted_at IS NULL
        RETURNING sku
    """),
        {
            "sku": f"OF-V{normalize_id(variant_id)}",
            "product": product_id,
            "variant": variant_id,
            "item": item["id"],
            "price": int(value),
            "currency": currency,
        },
    ).scalar_one_or_none()
    observe(connection, variant_id, "price", price)
    return local or connection.scalar(
        text("""
        SELECT sku FROM variants WHERE shopify_variant_id=:id AND deleted_at IS NULL
    """),
        {"id": variant_id},
    )


def mirror_inventory(connection, client, resource, *, attempts=None):
    levels = list(
        pages(
            client,
            INVENTORY,
            {"id": resource},
            "inventoryItem",
            "inventoryLevels",
            attempts=attempts,
        )
    )
    payload = {
        row["location"]["id"]: item["quantity"]
        for row in levels
        for item in row["quantities"]
        if item["name"] == "available"
    }
    mirror_json(connection, "shopify_mirror_inventory", resource, payload, simple=True)
    for location, quantity in payload.items():
        observe(connection, resource, "inventory:" + location, quantity)
    if os.environ.get("ORFATE_SHOPIFY_INVENTORY_AUDIT_ENABLED") == "true":
        location = os.environ.get("ORFATE_SHOPIFY_LOCATION_ID")
        try:
            gid(location, "Location")
        except ValueError as error:
            raise ShopifyError("shopify_inventory_audit_location") from error
        audit_checkout_inventory(connection, resource, location, payload.get(location))
    return 1


def audit_checkout_inventory(connection, resource, location, observed):
    if observed is not None and type(observed) is not int:
        raise ShopifyError("shopify_inventory_audit_quantity")
    rows = connection.execute(
        text("""
        SELECT v.available_quantity,NOT EXISTS (
              SELECT 1 FROM checkout_reservations r JOIN orders o ON o.id=r.order_id
              JOIN shopify_checkout_drafts d ON d.order_id=o.id
              WHERE r.variant_id=v.id AND o.status='pending_payment' AND o.deleted_at IS NULL
          )
          AND NOT EXISTS (
              SELECT 1 FROM shopify_outbox
              WHERE status='pending' AND action IN ('inventory_adjust','inventory_set')
                AND payload->>'target'=:item AND payload->>'location'=:location
          ) AS comparable
        FROM variants v JOIN products p ON p.id=v.product_id
        WHERE v.inventory_item_id=:item AND v.deleted_at IS NULL AND p.deleted_at IS NULL
        LIMIT 2
    """),
        {"item": resource, "location": location},
    ).all()
    if len(rows) == 1 and rows[0].comparable and rows[0].available_quantity is not None:
        record_difference(
            connection,
            resource,
            "checkout_inventory:" + location,
            rows[0].available_quantity,
            {"available": observed} if observed is None else observed,
        )


@cache
def customer_cipher():
    try:
        config = json.loads(os.environ["ORFATE_SHOPIFY_MIRROR_KEYS"])
        return Envelope(
            KmsMaster(os.environ["ORFATE_ADMIN_DATA_KEY_ARN"]),
            RuntimeKeys({"shopify_mirror": config}),
        )
    except (ValueError, KeyError, TypeError) as error:
        raise ShopifyError("shopify_mirror_key") from error


def write_private(connection, table, id_value, data):
    value = customer_cipher().encrypt(
        "shopify_mirror", table, "payload_enc", id_value, json.dumps(data).encode()
    )
    connection.execute(
        text(f"""
        INSERT INTO {table}(shopify_id,payload_enc,fetched_at) VALUES (:id,:payload,now())
        ON CONFLICT(shopify_id) DO UPDATE SET payload_enc=excluded.payload_enc,fetched_at=now(),
            version={table}.version+1,updated_at=now()
    """),
        {"id": id_value, "payload": value},
    )


def mirror_customer(connection, client, resource):
    row = client.execute(CUSTOMER, {"id": resource})["customer"]
    if row is not None:
        email = row.pop("defaultEmailAddress", None) or {}
        write_private(
            connection,
            "shopify_mirror_customers",
            resource,
            row | {"email": email.get("emailAddress")},
        )
        write_private(
            connection,
            "shopify_mirror_consents",
            resource,
            {
                "email": email.get("marketingState"),
                "opt_in": email.get("marketingOptInLevel"),
            },
        )
    else:
        for table in ("shopify_mirror_customers", "shopify_mirror_consents"):
            write_private(connection, table, resource, {"deleted": True})
    return 1


def mirror_discount(connection, client, resource):
    row = client.execute(DISCOUNT, {"id": resource})["discountNode"]
    observed = row["discount"] if row else {"deleted": True}
    mirror_json(connection, "shopify_mirror_discounts", resource, observed, simple=True)
    observe(connection, resource, "discount", observed, external_if_new=row is not None)
    return 1


@cache
def object_store():
    return boto3.client("s3")


def archive_image(url, bucket):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "cdn.shopify.com"
        or not parsed.path.startswith("/s/files/")
    ):
        raise ShopifyError("shopify_image_origin")
    with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
        try:
            with client.stream("GET", url) as response:
                if response.status_code != 200 or not response.headers.get(
                    "content-type", ""
                ).startswith("image/"):
                    raise ShopifyError("shopify_image_download")
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > 25_000_000:
                        raise ShopifyError("shopify_image_size")
        except httpx.TransportError as error:
            raise ShopifyError("shopify_image_download", retryable=True) from error
    digest = hashlib.sha256(data).hexdigest()
    key = "shopify-originals/" + digest
    object_store().put_object(
        Bucket=bucket,
        Key=key,
        Body=bytes(data),
        ChecksumSHA256=base64.b64encode(bytes.fromhex(digest)).decode(),
    )
    return key


def mirror_image(connection, image, product_gid, *, download):
    original = (image.get("originalSource") or {}).get("url")
    url = (image.get("image") or {}).get("url")
    previous = (
        connection.scalar(
            text("SELECT payload FROM shopify_mirror_images WHERE shopify_id=:id"),
            {"id": image["id"]},
        )
        or {}
    )
    payload = {k: v for k, v in image.items() if k != "originalSource"} | {
        "product_id": product_gid,
        "source_url": url,
    }
    if (
        previous.get("source_url") == url
        and previous.get("updatedAt") == image.get("updatedAt")
        and previous.get("object_path")
    ):
        payload["object_path"] = previous["object_path"]
    elif download and original:
        bucket = os.environ.get("ORFATE_SHOPIFY_MEDIA_BUCKET")
        if not bucket:
            raise ShopifyError("shopify_media_bucket")
        payload["object_path"] = archive_image(original, bucket)
    mirror_json(connection, "shopify_mirror_images", image["id"], payload)


def handle_compliance(connection, topic, resource):
    advisory(connection, f"shopify-compliance:{topic}:{resource}")
    if topic == CUSTOMERS_REDACT:
        owner = connection.scalar(
            text(
                "SELECT id FROM customers WHERE shopify_customer_id=:gid AND deleted_at IS NULL"
            ),
            {"gid": resource},
        )
        if owner is not None:
            connection.execute(
                text("""
                INSERT INTO consents(customer_id,channel,type,granted,recorded_at,source,text_version)
                VALUES (:owner,'email','marketing',false,now(),'shopify_compliance_redact','v11b-redact')
            """),
                {"owner": owner},
            )
            connection.execute(
                text(
                    "UPDATE outreach_contacts SET synced_at=NULL WHERE customer_id=:owner"
                ),
                {"owner": owner},
            )
    kind = "shopify_compliance_" + topic.replace("/", "_")
    content = (
        f"Shopify compliance request {topic} received for {resource}. "
        "Complete review under statutory retention rules."
    )
    existing = connection.scalar(
        text(
            "SELECT 1 FROM alerts WHERE type=:kind AND content=:content AND status='open' LIMIT 1"
        ),
        {"kind": kind, "content": content},
    )
    if not existing:
        alert(connection, kind, content)
    return "processed"


def handle_event(connection, topic, resource):
    if not resource:
        return "deferred"
    if topic in COMPLIANCE_TOPICS:
        return handle_compliance(connection, topic, resource)
    kind = "customers" if topic == EMAIL_CONSENT else topic.split("/", 1)[0]
    handler = {
        "products": mirror_product,
        "inventory_levels": mirror_inventory,
        "customers": mirror_customer,
        "discounts": mirror_discount,
    }.get(kind)
    if handler is None:
        return "deferred"
    advisory(connection, "shopify-reconciliation")
    advisory(connection, f"shopify-sync:{resource}")
    handler(connection, configured_client(), resource)
    return "processed"
