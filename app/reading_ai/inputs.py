from app.algorithms.public_projection import public_reading


def reading_inputs(result: dict, *, for_self: bool) -> dict:
    """Volume 4 §10.2. Select individual fields from the trusted engine output."""
    public = public_reading(result)
    current = result.get("current_demand")
    judgement = result["judgement"]
    return {
        "pillars": public["chart"].get("pillars"),
        "pillar_alternatives": public["chart"].get("pillar_alternatives"),
        "pattern": judgement.get("pattern"),
        "basis": judgement.get("basis"),
        "tiers_display": public["judgement"]["tiers_display"],
        "chart_composition": public["chart_composition"],
        "natal_demand": public["natal_demand"],
        "current_demand": current["composition"] if current else None,
        "dayun": current.get("dayun") if current else None,
        "liunian": current.get("liunian") if current else None,
        "urgency": current.get("urgency") if current else None,
        "robust": result["mode"] == "robust",
        "language": "en",
        "subject": "you" if for_self else "the other person",
    }


def fallback_copy(versions, result):
    if result["no_recommendation"]:
        return versions["uncertain"]
    if result.get("current_demand") is None:
        return versions["no_current"]
    if result["mode"] == "robust":
        return versions["robust"]
    return versions["default"]
