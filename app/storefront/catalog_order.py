from itertools import groupby
from math import isfinite

from app.algorithms.engine_adapter import ELEMENTS
from app.catalog import ELEMENT_NAMES, display_attributes

ATTRIBUTE_KEYS = {name: key for key, name in ELEMENT_NAMES.items()}
DIMENSIONS = {"sales", "new", "featured", "pinned"}


def composition(row):
    if any(row[key] is None for key in ELEMENTS):
        return None
    vector = {key: float(row[key]) for key in ELEMENTS}
    if (
        all(0 <= share <= 100 for share in vector.values())
        and abs(sum(vector.values()) - 100) < 0.01
    ):
        return vector
    return None


def attributes(vector, minimum):
    return [
        ATTRIBUTE_KEYS[name] for name in display_attributes(vector, minimum=minimum)
    ]


def system_key(product, rules, now):
    if not rules:
        return (not product["in_stock"], -product["created_at"].timestamp())
    values = {
        "sales": product["sales"],
        "new": 1 / (1 + max(0, (now - product["created_at"]).days)),
        "featured": "featured" in product["tags"],
        "pinned": "pinned" in product["tags"],
    }
    return (
        not product["in_stock"],
        -sum(weight * values[dimension] for dimension, weight in rules),
    )


def usable_rules(rows):
    rules = [(row["dimension"], float(row["weight"])) for row in rows]
    if any(
        dimension not in DIMENSIONS or not isfinite(weight) or weight < 0
        for dimension, weight in rules
    ):
        return []
    return rules


def sections(products, mode, ranking, order, rules, now):
    def system(code):
        return system_key(products[code], rules, now)

    def system_sorted(codes):
        return sorted(codes, key=lambda code: (*system(code), code))

    neutral = [code for code, row in products.items() if row["attributeless"]]
    if mode.startswith("all_"):
        codes = (
            neutral
            if mode == "all_attributeless"
            else [code for code, row in products.items() if not row["attributeless"]]
        )
        result = {"pieces": system_sorted(codes)}
    else:
        ranked = []
        unmatched = []
        if ranking:
            for _, cohort in groupby(ranking["ranked"], key=lambda entry: entry["fit"]):
                ranked.extend(sorted((entry["sku"] for entry in cohort), key=system))
            unmatched = system_sorted(entry["sku"] for entry in ranking["zero_fit"])
            unmatched.extend(entry["sku"] for entry in ranking["excluded"])
        result = {
            "recommended": ranked,
            "attributeless": system_sorted(neutral),
            "unmatched": unmatched,
        }
    if order != "system":
        field = "sales" if order == "sales_desc" else "price"
        direction = 1 if order == "price_asc" else -1

        def alternate(code):
            value = products[code][field]
            return (value is None, direction * (value or 0), code)

        result = {
            section: sorted(codes, key=alternate) for section, codes in result.items()
        }
    return result
