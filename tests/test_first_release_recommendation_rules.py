from datetime import UTC, datetime, timedelta
from importlib import import_module
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from app.storefront.catalog_order import DIMENSIONS
from tests.test_reading_workflow import onboard, readings  # noqa: F401

FIXED_NOW = datetime(2026, 12, 7, 12, 0, 0, tzinfo=UTC)


def test_first_release_merch_rules_defaults_partitions_and_fallbacks(
    readings,  # noqa: F811
    database,
    monkeypatch,
):
    monkeypatch.setenv("ORFATE_STOREFRONT_CATALOG_ENABLED", "true")
    catalog_module = import_module("app.storefront.catalog")
    monkeypatch.setattr(catalog_module, "now_utc", lambda: FIXED_NOW)

    # 1. Freshly migrated DB has empty merch_rules and profit margin is excluded from DIMENSIONS
    assert DIMENSIONS == {"sales", "new", "featured", "pinned"}
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute("SELECT id FROM merch_rules").fetchall() == []

    customer = onboard(readings)
    category = "rec-accept-" + uuid4().hex[:8]

    with psycopg.connect(database, user="postgres") as db:
        cust_pk = db.execute(
            "SELECT id FROM customers WHERE shopify_customer_id=%s", (customer,)
        ).fetchone()[0]
        prof_self = db.execute(
            """
            INSERT INTO profiles (profile_no, owner_customer_id, is_self, source, subject_name, reminder_birthday, reminder_change)
            VALUES (%s, %s, true, 'local', 'Self', false, false) RETURNING id
            """,
            ("PR-" + uuid4().hex[:10], cust_pk),
        ).fetchone()[0]
        db.execute(
            """
            INSERT INTO readings (
                reading_no, profile_id, is_current, engine_version, computed_at, when_utc,
                result_enc, mode, no_recommendation,
                tiers_exclusion, tiers_display, natal_demand, current_demand, valid_until
            ) VALUES (
                %s, %s, true, 'v1.3.0', %s, %s,
                '\\x00'::bytea, 'exact', false,
                %s, %s, %s, NULL, NULL
            )
            """,
            (
                "RD-" + uuid4().hex[:12],
                prof_self,
                FIXED_NOW,
                FIXED_NOW,
                Jsonb(
                    {
                        "wood": "xian",
                        "fire": "ji",
                        "earth": "chou",
                        "metal": "yong",
                        "water": "xi",
                    }
                ),
                Jsonb(
                    {
                        "wood": "xian",
                        "fire": "ji",
                        "earth": "chou",
                        "metal": "yong",
                        "water": "xi",
                    }
                ),
                Jsonb({"wood": 0, "fire": 0, "earth": 0, "metal": 80, "water": 20}),
            ),
        )
        norec_no = "PR-" + uuid4().hex[:10]
        prof_norec = db.execute(
            """
            INSERT INTO profiles (profile_no, owner_customer_id, is_self, source, subject_name, reminder_birthday, reminder_change)
            VALUES (%s, %s, false, 'local', 'NoRec', false, false) RETURNING id
            """,
            (norec_no, cust_pk),
        ).fetchone()[0]
        db.execute(
            """
            INSERT INTO readings (
                reading_no, profile_id, is_current, engine_version, computed_at, when_utc,
                result_enc, mode, no_recommendation,
                tiers_exclusion, tiers_display, natal_demand, current_demand, valid_until
            ) VALUES (
                %s, %s, true, 'v1.3.0', %s, %s,
                '\\x00'::bytea, 'robust', true,
                %s, %s, %s, NULL, NULL
            )
            """,
            (
                "RD-" + uuid4().hex[:12],
                prof_norec,
                FIXED_NOW,
                FIXED_NOW,
                Jsonb(
                    {
                        "wood": "xian",
                        "fire": "ji",
                        "earth": "chou",
                        "metal": "yong",
                        "water": "xi",
                    }
                ),
                Jsonb(
                    {
                        "wood": "uncertain",
                        "fire": "uncertain",
                        "earth": "uncertain",
                        "metal": "yong",
                        "water": "uncertain",
                    }
                ),
                Jsonb({"wood": 0, "fire": 0, "earth": 0, "metal": 80, "water": 20}),
            ),
        )

        cat_pk = db.execute(
            "INSERT INTO categories (name) VALUES (%s) RETURNING id", (category,)
        ).fetchone()[0]

        fixtures = [
            (
                "P-FIT-HIGH-SOLD",
                (0, 0, 0, 80, 20),
                False,
                0,
                9000,
                2,
                0,
                ["material:Silver"],
            ),
            (
                "P-TIE-A-OLD-SALES",
                (0, 0, 0, 50, 50),
                False,
                5,
                6000,
                30,
                10,
                ["material:Quartz"],
            ),
            (
                "P-TIE-B-NEW-PLAIN",
                (0, 0, 0, 50, 50),
                False,
                5,
                7000,
                1,
                0,
                ["material:Quartz"],
            ),
            (
                "P-TIE-C-MID-FEATURED",
                (0, 0, 0, 50, 50),
                False,
                5,
                5000,
                10,
                0,
                ["material:Quartz", "featured"],
            ),
            (
                "P-TIE-D-SAME-TIME-Z",
                (0, 0, 0, 50, 50),
                False,
                5,
                5500,
                15,
                0,
                ["material:Obsidian"],
            ),
            (
                "P-TIE-D-SAME-TIME-A",
                (0, 0, 0, 50, 50),
                False,
                5,
                5600,
                15,
                0,
                ["material:Obsidian"],
            ),
            (
                "P-TIE-E-SOLD-PINNED",
                (0, 0, 0, 50, 50),
                False,
                0,
                4000,
                0,
                50,
                ["material:Quartz", "pinned"],
            ),
            (
                "P-ZERO-OLD-STOCK",
                (100, 0, 0, 0, 0),
                False,
                5,
                3000,
                20,
                8,
                ["material:Jade"],
            ),
            (
                "P-ZERO-NEW-STOCK",
                (100, 0, 0, 0, 0),
                False,
                5,
                3500,
                2,
                0,
                ["material:Jade"],
            ),
            (
                "P-ZERO-SOLD-NEW",
                (100, 0, 0, 0, 0),
                False,
                0,
                3100,
                1,
                20,
                ["material:Jade"],
            ),
            (
                "P-EXCL-1-HIGH-JI",
                (0, 80, 0, 20, 0),
                False,
                0,
                8000,
                5,
                0,
                ["material:Agate"],
            ),
            (
                "P-EXCL-2-LOW-JI",
                (0, 30, 0, 70, 0),
                False,
                5,
                2000,
                1,
                99,
                ["material:Agate", "pinned"],
            ),
            ("P-NEUTRAL-OLD", None, True, 5, 2500, 15, 0, ["material:Cord"]),
            ("P-NEUTRAL-NEW", None, True, 5, 2600, 1, 0, ["material:Cord"]),
        ]
        prefix = uuid4().hex[:6]
        for idx, (
            code,
            comp,
            neutral,
            stock,
            price,
            age_days,
            sales_n,
            tags,
        ) in enumerate(fixtures, 1):
            gid = f"gid://shopify/Product/{prefix}{idx:03d}"
            prod_pk = db.execute(
                """
                INSERT INTO products (product_code, shopify_product_id, category_id, attributeless, published, created_at)
                VALUES (%s, %s, %s, %s, true, %s) RETURNING id
                """,
                (code, gid, cat_pk, neutral, FIXED_NOW - timedelta(days=age_days)),
            ).fetchone()[0]
            db.execute(
                "INSERT INTO shopify_mirror_products (shopify_id, payload, fetched_at) VALUES (%s, %s, %s)",
                (
                    gid,
                    Jsonb(
                        {
                            "status": "ACTIVE",
                            "title": code,
                            "handle": code.lower(),
                            "tags": tags,
                        }
                    ),
                    FIXED_NOW,
                ),
            )
            if comp is not None:
                comp_pk = db.execute(
                    """
                    INSERT INTO product_compositions (product_id, wood, fire, earth, metal, water, structure, code_version, computed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, '{}', 'accept', %s) RETURNING id
                    """,
                    (prod_pk, *comp, FIXED_NOW),
                ).fetchone()[0]
                db.execute(
                    "UPDATE products SET composition_id=%s WHERE id=%s",
                    (comp_pk, prod_pk),
                )
            var_pk = db.execute(
                """
                INSERT INTO variants (sku, product_id, shopify_variant_id, price_minor, currency, available_quantity)
                VALUES (%s, %s, %s, %s, 'USD', %s) RETURNING id
                """,
                (
                    f"{code}-{prefix}",
                    prod_pk,
                    f"gid://shopify/ProductVariant/{prefix}{idx:03d}",
                    price,
                    stock,
                ),
            ).fetchone()[0]
            if sales_n > 0:
                ord_pk = db.execute(
                    """
                    INSERT INTO orders (order_no, group_no, customer_id, type, status, subtotal_minor, discount_minor, shipping_minor, tax_minor, total_minor, currency)
                    VALUES (%s, %s, %s, 'normal', 'paid', %s, 0, 0, 0, %s, 'USD') RETURNING id
                    """,
                    (
                        f"OF-{uuid4().hex.upper()}",
                        f"G-{uuid4().hex[:8]}",
                        cust_pk,
                        price * sales_n,
                        price * sales_n,
                    ),
                ).fetchone()[0]
                for _ in range(sales_n):
                    db.execute(
                        "INSERT INTO order_items (order_id, variant_id, is_gift) VALUES (%s, %s, false)",
                        (ord_pk, var_pk),
                    )

    def fetch(**extra):
        res = readings("/listing", customer=customer, category=category, **extra)
        assert res.status_code == 200, res.text
        return res

    def sec_codes(res):
        return {k: [i["code"] for i in v] for k, v in res.json()["sections"].items()}

    def set_rules(rows):
        with psycopg.connect(database, user="postgres") as db:
            db.execute("DELETE FROM merch_rules")
            for dim, weight, status in rows:
                db.execute(
                    "INSERT INTO merch_rules (dimension, weight, status) VALUES (%s, %s, %s)",
                    (dim, weight, status),
                )

    def catalog_alerts():
        with psycopg.connect(database, user="postgres") as db:
            return db.execute(
                "SELECT type, severity, content, status FROM alerts WHERE type LIKE 'storefront_catalog_%' ORDER BY id"
            ).fetchall()

    try:
        # 2. Default empty rules -> stock -> recency -> code, deterministic & zero leakage
        r1 = fetch(mode="self", period="lifetime")
        r2 = fetch(mode="self", period="lifetime")
        assert r1.text == r2.text
        for token in (
            '"fit"',
            '"score"',
            '"composition"',
            '"natal_demand"',
            '"margin"',
            '"cost"',
            '"weight"',
        ):
            assert token not in r1.text
        expected_fallback = {
            "recommended": [
                "P-FIT-HIGH-SOLD",
                "P-TIE-B-NEW-PLAIN",
                "P-TIE-C-MID-FEATURED",
                "P-TIE-D-SAME-TIME-A",
                "P-TIE-D-SAME-TIME-Z",
                "P-TIE-A-OLD-SALES",
                "P-TIE-E-SOLD-PINNED",
            ],
            "attributeless": ["P-NEUTRAL-NEW", "P-NEUTRAL-OLD"],
            "unmatched": [
                "P-ZERO-NEW-STOCK",
                "P-ZERO-OLD-STOCK",
                "P-ZERO-SOLD-NEW",
                "P-EXCL-2-LOW-JI",
                "P-EXCL-1-HIGH-JI",
            ],
        }
        assert sec_codes(r1) == expected_fallback
        assert catalog_alerts() == []

        # Legal weights: sales=10 & featured=10,new=1 change only within-cohort order; partitions stay invariant
        set_rules([("sales", 10, "active")])
        sales_order = sec_codes(fetch(mode="self", period="lifetime"))
        assert sales_order["recommended"] == [
            "P-FIT-HIGH-SOLD",
            "P-TIE-A-OLD-SALES",
            "P-TIE-B-NEW-PLAIN",
            "P-TIE-C-MID-FEATURED",
            "P-TIE-D-SAME-TIME-A",
            "P-TIE-D-SAME-TIME-Z",
            "P-TIE-E-SOLD-PINNED",
        ]
        assert sales_order["unmatched"] == [
            "P-ZERO-OLD-STOCK",
            "P-ZERO-NEW-STOCK",
            "P-ZERO-SOLD-NEW",
            "P-EXCL-2-LOW-JI",
            "P-EXCL-1-HIGH-JI",
        ]

        # Filter preserves relative order
        filtered_quartz = sec_codes(
            fetch(mode="self", period="lifetime", materials="Quartz")
        )["recommended"]
        assert filtered_quartz == [
            "P-TIE-A-OLD-SALES",
            "P-TIE-B-NEW-PLAIN",
            "P-TIE-C-MID-FEATURED",
            "P-TIE-E-SOLD-PINNED",
        ]

        set_rules([("featured", 10, "active"), ("new", 1, "active")])
        feat_order = sec_codes(fetch(mode="self", period="lifetime"))
        assert feat_order["recommended"][:3] == [
            "P-FIT-HIGH-SOLD",
            "P-TIE-C-MID-FEATURED",
            "P-TIE-B-NEW-PLAIN",
        ]
        assert set(feat_order["recommended"]) == set(expected_fallback["recommended"])
        assert set(feat_order["unmatched"]) == set(expected_fallback["unmatched"])
        assert feat_order["unmatched"][3:] == ["P-EXCL-2-LOW-JI", "P-EXCL-1-HIGH-JI"]

        # No-recommendation hides recommended & unmatched
        norec = fetch(mode="other", profile_id=norec_no, period="lifetime")
        assert norec.json()["no_recommendation"] is True
        assert sec_codes(norec) == {
            "recommended": [],
            "attributeless": ["P-NEUTRAL-NEW", "P-NEUTRAL-OLD"],
            "unmatched": [],
        }

        # 3. Invalid rules (profit_margin, unknown dimension, negative weight) -> fallback + alert
        for invalid in (
            [("profit_margin", 10, "active")],
            [("unknown_dim", 5, "active")],
            [("sales", -5, "active")],
        ):
            set_rules(invalid)
            assert sec_codes(fetch(mode="self", period="lifetime")) == expected_fallback
        assert catalog_alerts() == [
            (
                "storefront_catalog_merch_rules",
                "important",
                "Unrecognized catalog rules. Using stock and recency.",
                "open",
            )
        ]

        # Bad composition exits matching + alert, other products unaffected
        set_rules([])
        with psycopg.connect(database, user="postgres") as db:
            bad_gid = f"gid://shopify/Product/{prefix}999"
            bad_pk = db.execute(
                """
                INSERT INTO products (product_code, shopify_product_id, category_id, attributeless, published, created_at)
                VALUES ('P-BAD-COMP', %s, %s, false, true, %s) RETURNING id
                """,
                (bad_gid, cat_pk, FIXED_NOW),
            ).fetchone()[0]
            db.execute(
                "INSERT INTO shopify_mirror_products (shopify_id, payload, fetched_at) VALUES (%s, %s, %s)",
                (
                    bad_gid,
                    Jsonb(
                        {
                            "status": "ACTIVE",
                            "title": "P-BAD-COMP",
                            "handle": "p-bad-comp",
                            "tags": [],
                        }
                    ),
                    FIXED_NOW,
                ),
            )
            bad_comp = db.execute(
                """
                INSERT INTO product_compositions (product_id, wood, fire, earth, metal, water, structure, code_version, computed_at)
                VALUES (%s, 20, 20, 20, 20, 10, '{}', 'accept-bad', %s) RETURNING id
                """,
                (bad_pk, FIXED_NOW),
            ).fetchone()[0]
            db.execute(
                "UPDATE products SET composition_id=%s WHERE id=%s", (bad_comp, bad_pk)
            )
            db.execute(
                """
                INSERT INTO variants (sku, product_id, shopify_variant_id, price_minor, currency, available_quantity)
                VALUES (%s, %s, %s, 4500, 'USD', 5)
                """,
                (
                    f"P-BAD-COMP-{prefix}",
                    bad_pk,
                    f"gid://shopify/ProductVariant/{prefix}999",
                ),
            )

        assert sec_codes(fetch(mode="self", period="lifetime")) == expected_fallback
        assert (
            "storefront_catalog_composition",
            "important",
            "Invalid composition for P-BAD-COMP",
            "open",
        ) in catalog_alerts()
    finally:
        set_rules([])
