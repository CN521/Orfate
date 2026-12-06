from datetime import UTC, datetime, timedelta

from app.storefront.catalog_data import SHOPIFY_HANDLE
from app.storefront.catalog_order import sections


def test_catalog_sort_preserves_fit_cohorts_and_engine_exclusion_order():
    now = datetime(2026, 1, 5, tzinfo=UTC)

    def item(stock, price, age, neutral=False):
        return {
            "attributeless": neutral,
            "in_stock": stock,
            "price": price,
            "sales": 0,
            "tags": set(),
            "created_at": now - timedelta(days=age),
        }

    products = {
        "sold-higher-fit": item(False, 800, 1),
        "sold-tie": item(False, 900, 1),
        "stock-tie": item(True, 700, 2),
        "zero-old": item(True, 200, 3),
        "zero-new": item(True, 300, 1),
        "excluded-first": item(False, 500, 1),
        "excluded-second": item(True, 100, 1),
        "neutral": item(True, 100, 1, True),
    }
    ranking = {
        "ranked": [
            {"sku": "sold-higher-fit", "fit": 90},
            {"sku": "sold-tie", "fit": 80},
            {"sku": "stock-tie", "fit": 80},
        ],
        "zero_fit": [{"sku": "zero-old"}, {"sku": "zero-new"}],
        "excluded": [{"sku": "excluded-first"}, {"sku": "excluded-second"}],
    }

    default = sections(products, "self", ranking, "system", [], now)
    assert default == {
        "recommended": ["sold-higher-fit", "stock-tie", "sold-tie"],
        "attributeless": ["neutral"],
        "unmatched": ["zero-new", "zero-old", "excluded-first", "excluded-second"],
    }
    assert sections(products, "self", ranking, "price_asc", [], now) == {
        "recommended": ["stock-tie", "sold-higher-fit", "sold-tie"],
        "attributeless": ["neutral"],
        "unmatched": ["excluded-second", "zero-old", "zero-new", "excluded-first"],
    }
    assert sections(products, "self", None, "system", [], now) == {
        "recommended": [],
        "attributeless": ["neutral"],
        "unmatched": [],
    }


def test_shopify_handle_accepts_unicode_and_rejects_path_injection():
    for valid in (
        "orfate-test-piece",
        "chumu-green-phantom-bracelet-初木-绿幽灵手串",
        "zhishui-obsidian-bracelet-止水-黑曜石手串",
    ):
        assert SHOPIFY_HANDLE.fullmatch(valid), valid

    for invalid in (
        "",
        ".",
        "..",
        "../admin",
        "foo..bar",
        "a/b",
        "a\\b",
        "a?b=1",
        "a#frag",
        "a%2fb",
        "has space",
        "bad\nchar",
    ):
        assert not SHOPIFY_HANDLE.fullmatch(invalid), invalid
