"""Seed the synthetic products rendered by the local storefront preview."""

import json
import os
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

CATALOG = (
    Path(__file__).resolve().parents[1] / "frontend/storefront/preview/catalog.json"
)


def seed(dsn):
    fields = conninfo_to_dict(dsn)
    if fields.get("host") not in ("127.0.0.1", "localhost", "::1") or fields.get(
        "hostaddr", fields.get("host")
    ) not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Use a local preview database")
    with psycopg.connect(dsn) as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext('orfate.catalog.preview'))")
        category = db.execute(
            "SELECT id FROM categories WHERE name='Preview pieces' AND deleted_at IS NULL"
        ).fetchone()
        if not category:
            category = db.execute(
                "INSERT INTO categories(name) VALUES ('Preview pieces') RETURNING id"
            ).fetchone()
        for item in json.loads(CATALOG.read_text(encoding="utf-8")):
            code, base, composition = item["code"], item["base"], item["composition"]
            gid = f"gid://shopify/Product/{base}"
            db.execute(
                """
                INSERT INTO shopify_mirror_products(shopify_id,payload,fetched_at)
                VALUES (%s,%s,now()) ON CONFLICT (shopify_id) DO NOTHING
                """,
                (
                    gid,
                    Jsonb(
                        {
                            "status": "ACTIVE",
                            "title": item["title"],
                            "handle": item["handle"],
                            "tags": (["series:Studies"] if composition else [])
                            + [f"material:{item['material']}"],
                        }
                    ),
                ),
            )
            if image := item.get("image"):
                db.execute(
                    """
                    INSERT INTO shopify_mirror_images(shopify_id,payload,fetched_at)
                    VALUES (%s,%s,now()) ON CONFLICT (shopify_id) DO NOTHING
                    """,
                    (
                        f"gid://shopify/MediaImage/{base}",
                        Jsonb({"product_id": gid, "source_url": f"/preview/{image}"}),
                    ),
                )
            row = db.execute(
                """
                INSERT INTO products(product_code,shopify_product_id,category_id,attributeless,published)
                VALUES (%s,%s,%s,%s,true) ON CONFLICT (product_code) DO NOTHING RETURNING id
                """,
                (code, gid, category[0], composition is None),
            ).fetchone()
            if row is None:
                continue
            product = row[0]
            if composition:
                version = db.execute(
                    """
                    INSERT INTO product_compositions(product_id,wood,fire,earth,metal,water,structure,code_version,computed_at)
                    VALUES (%s,%s,%s,%s,%s,%s,'{}','preview',now()) RETURNING id
                    """,
                    (product, *composition),
                ).fetchone()[0]
                db.execute(
                    "UPDATE products SET composition_id=%s WHERE id=%s",
                    (version, product),
                )
            for index, increment, available in [(1, 0, 5), (2, 400, 0)]:
                db.execute(
                    """
                    INSERT INTO variants(sku,product_id,shopify_variant_id,price_minor,currency,available_quantity)
                    VALUES (%s,%s,%s,%s,'USD',%s)
                    """,
                    (
                        f"{code}-{index}",
                        product,
                        f"gid://shopify/ProductVariant/{base + index}",
                        item["price"] + increment,
                        available,
                    ),
                )


if __name__ == "__main__":
    seed(os.environ["ORFATE_PREVIEW_CATALOG_DATABASE_URL"])
    print("Local preview catalog is ready.")
