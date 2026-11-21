"""Select only the storefront fields listed in volume 2 §1.4."""

from copy import deepcopy

from app.algorithms.engine_adapter import ELEMENTS


def _elements(values):
    if values is None:
        return None
    return {key: deepcopy(values[key]) for key in ELEMENTS if key in values}


def public_reading(reading: dict) -> dict:
    current = reading.get("current_demand")
    chart = reading["chart"]
    chart_composition = reading["chart_composition"]
    return {
        "mode": reading["mode"],
        "no_recommendation": reading["no_recommendation"],
        "chart": {
            key: deepcopy(chart[key])
            for key in ("pillars", "pillar_alternatives")
            if key in chart
        },
        "chart_composition": {
            key: _elements(chart_composition[key])
            for key in ("center", "range")
            if key in chart_composition
        },
        "judgement": {
            "tiers_display": _elements(reading["judgement"]["tiers_display"])
        },
        "natal_demand": _elements(reading["natal_demand"]),
        "current_demand": _public_current(current) if current is not None else None,
    }


def _public_current(current):
    result = {
        "composition": _elements(current["composition"]),
        "valid_until": current["valid_until"],
    }
    for key in ("dayun", "liunian"):
        if key in current and (current[key] is None or isinstance(current[key], str)):
            result[key] = current[key]
    return result


def public_recommendations(ranked: dict | None) -> dict | None:
    if ranked is None:
        return None
    return {
        group: [row["sku"] for row in ranked[group]]
        for group in ("ranked", "zero_fit", "excluded")
    }
