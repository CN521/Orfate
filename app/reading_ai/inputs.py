from app.algorithms.public_projection import public_reading

ZH_FALLBACK_COPY = {
    "default": "解读参考 · 留意此番推演中为您带来助益的元素，以及它与命局中最显突出元素之间的呼应。不妨从最吸引您目光的色彩与材质开始感受。",
    "robust": "解读参考 · 当出生时辰为大致区间时，建议优先关注跨多个可能排盘仍保持稳定的五行走向，将其余不确定细节留作开放观察。",
    "uncertain": "解读参考 · 当前出生时间范围较宽，暂难以给出单一确定的方向。您可以先静心欣赏五行构成比例，将具体解读保留为开放参考。",
    "no_current": "解读参考 · 建议先从本命的五行格局读起，您可以独立感受这份长期基调，而不必受当期流转的限制。",
}


def normalize_lang(lang: str | None) -> str:
    if isinstance(lang, str) and lang.strip().lower().startswith("zh"):
        return "zh"
    return "en"


def reading_inputs(result: dict, *, for_self: bool, lang: str = "en") -> dict:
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
        "language": normalize_lang(lang),
        "subject": "you" if for_self else "the other person",
    }


def fallback_copy(versions, result, *, lang: str = "en"):
    if result["no_recommendation"]:
        key = "uncertain"
    elif result.get("current_demand") is None:
        key = "no_current"
    elif result["mode"] == "robust":
        key = "robust"
    else:
        key = "default"
    if normalize_lang(lang) == "zh":
        zh_override = versions.get(f"{key}_zh") if isinstance(versions, dict) else None
        if isinstance(zh_override, str) and zh_override.strip():
            return zh_override
        return ZH_FALLBACK_COPY[key]
    return versions[key]
