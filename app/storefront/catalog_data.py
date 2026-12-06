import logging
import re
from datetime import datetime
from urllib.parse import urlsplit

from app.algorithms.engine_adapter import ELEMENTS
from app.storefront.catalog_order import attributes, composition, usable_rules

logger = logging.getLogger(__name__)
SHOPIFY_HANDLE = re.compile(r"(?!\.)(?!.*\.\.)[^\s/?#%\\\x00-\x1f\x7f]{1,255}")

PRODUCTS = """
SELECT p.id,p.product_code,p.attributeless,p.created_at,c.name AS category,
       pc.wood,pc.fire,pc.earth,pc.metal,pc.water,
       m.payload->>'title' AS title,m.payload->>'handle' AS handle,
       m.payload->'tags' AS tags,
       COALESCE(stock.in_stock,false) AS in_stock,
       COALESCE(stock.has_unavailable_variant,false) AS has_unavailable_variant,
       stock.price, stock.currency,
       COALESCE(sales.sold,0) AS sales
FROM products p
JOIN shopify_mirror_products m ON m.shopify_id=p.shopify_product_id
LEFT JOIN categories c ON c.id=p.category_id AND c.deleted_at IS NULL
LEFT JOIN product_compositions pc ON pc.id=p.composition_id AND pc.product_id=p.id
LEFT JOIN LATERAL (
    SELECT bool_or(x.available_quantity>0) AS in_stock,
           bool_or(x.available_quantity<=0) AS has_unavailable_variant,
           min(x.price_minor) AS price,min(x.currency) AS currency
    FROM variants x WHERE x.product_id=p.id AND x.deleted_at IS NULL
) stock ON true
LEFT JOIN LATERAL (
    SELECT count(*) AS sold FROM order_items i
    JOIN variants x ON x.id=i.variant_id
    JOIN orders o ON o.id=i.order_id AND o.deleted_at IS NULL
    WHERE x.product_id=p.id AND i.deleted_at IS NULL
      AND o.status IN ('paid','fulfilled','shipped','delivered','completed')
) sales ON true
WHERE p.published AND p.deleted_at IS NULL AND m.payload->>'status'='ACTIVE'
  AND (%(codes)s::text[] IS NULL OR p.product_code=ANY(%(codes)s::text[]))
  AND (%(category)s::text IS NULL OR c.name=%(category)s)
ORDER BY p.product_code
"""


def tag_values(tags, prefix):
    return {
        item[len(prefix) :].strip()
        for item in tags
        if item.startswith(prefix) and item[len(prefix) :].strip()
    }


def active_promotions(connection, now, codes):
    promos = {}
    for row in connection.execute(
        "SELECT * FROM storefront_catalog_promotions ORDER BY title,ends_at"
    ):
        targets, title = row["product_codes"], row["title"]
        if not isinstance(targets, list) or not title or len(title) > 160:
            continue
        try:
            start = (
                datetime.fromisoformat(row["starts_at"]) if row["starts_at"] else now
            )
            end = datetime.fromisoformat(row["ends_at"]) if row["ends_at"] else None
            if start > now or (end is not None and end <= now):
                continue
        except (TypeError, ValueError):
            continue
        promotion = {
            "title": title,
            "condition": row["condition"][:240] if row["condition"] else None,
            "ends_at": end.isoformat() if end else None,
        }
        for code in targets:
            if isinstance(code, str) and code in codes:
                entries = promos.setdefault(code, [])
                if promotion not in entries:
                    entries.append(promotion)
    return promos


def catalog(connection, now, *, codes=None, category=None, promos=True):
    setting = connection.execute(
        "SELECT attribute_minimum FROM storefront_catalog_settings"
    ).fetchone()
    minimum = setting["attribute_minimum"] if setting else 10
    if type(minimum) not in (int, float) or not 0 <= minimum <= 100:
        minimum = 10
    rows = connection.execute(PRODUCTS, {"codes": codes, "category": category})
    products = {}
    for row in rows:
        code = row["product_code"]
        vector = None if row["attributeless"] else composition(row)
        if vector is None and not row["attributeless"]:
            logger.warning("Catalog composition invalid for product %s", code)
            connection.execute("SELECT storefront_catalog_alert(%s)", (code,))
        row["composition"] = vector
        row["attributes"] = attributes(vector, minimum)
        row["element"] = max(ELEMENTS, key=vector.__getitem__) if vector else None
        row["tags"] = {tag for tag in (row["tags"] or []) if isinstance(tag, str)}
        row["materials"] = tag_values(row["tags"], "material:")
        row["series"] = tag_values(row["tags"], "series:")
        products[code] = row
    offers = active_promotions(connection, now, products) if promos and products else {}
    for code, row in products.items():
        row["promotions"] = offers.get(code, [])
    return products


def rules(connection, now):
    rows = connection.execute(
        """
        SELECT dimension,weight FROM merch_rules
        WHERE deleted_at IS NULL AND status='active'
          AND (starts_at IS NULL OR starts_at<=%s) AND (ends_at IS NULL OR ends_at>%s)
        ORDER BY id
        """,
        (now, now),
    ).fetchall()
    result = usable_rules(rows)
    if rows and not result:
        logger.warning(
            "Catalog merchandise rules invalid, using availability and recency"
        )
        connection.execute("SELECT storefront_catalog_alert()")
    return result


def image_url(value):
    if not isinstance(value, str):
        return None
    try:
        url = urlsplit(value)
        if (
            url.scheme == "https"
            and url.hostname == "cdn.shopify.com"
            and not (url.username or url.password or url.port)
        ):
            return value
        if value.startswith("/preview/") and not url.netloc and not url.scheme:
            return value
    except ValueError:
        pass
    return None


def cards(connection, products):
    rows = connection.execute(
        """
        SELECT p.product_code,m.payload->>'source_url' AS url
        FROM shopify_mirror_images m
        JOIN products p ON p.shopify_product_id=m.payload->>'product_id'
        WHERE p.product_code=ANY(%s)
        ORDER BY p.product_code,m.id
        """,
        (list(products),),
    )
    images = {}
    for row in rows:
        url = image_url(row["url"])
        if url:
            product_images = images.setdefault(row["product_code"], [])
            if len(product_images) < 2 and url not in product_images:
                product_images.append(url)
    return {
        code: {
            "title": product["title"],
            "handle": product["handle"],
            "images": images.get(code, []),
            "price_minor": product["price"],
            "currency": product["currency"],
            "in_stock": product["in_stock"],
            "has_unavailable_variant": product["has_unavailable_variant"],
            "materials": sorted(product["materials"]),
            "promotion": product["promotions"][0] if product["promotions"] else None,
        }
        for code, product in products.items()
        if product["title"] and SHOPIFY_HANDLE.fullmatch(product["handle"] or "")
    }
