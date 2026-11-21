from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from math import isfinite
from numbers import Real
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.algorithms.reference import engine

ELEMENTS = ("wood", "fire", "earth", "metal", "water")


class EngineInputError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(code, message)

    def __str__(self):
        return self.args[1]


def _number(value) -> bool:
    try:
        return (
            isinstance(value, (Real, Decimal))
            and not isinstance(value, bool)
            and isfinite(value)
        )
    except (TypeError, OverflowError):
        return False


def validate_birth(birth: Mapping) -> None:
    if not isinstance(birth, Mapping):
        raise EngineInputError("validation_failed", "Birth data must be a mapping")
    precision, hour, minute = (
        birth.get(key) for key in ("time_precision", "hour", "minute")
    )
    if precision == "unknown":
        raise EngineInputError("time_unknown", "Birth time is unknown")
    if precision not in ("exact", "hour", "approx"):
        raise EngineInputError("time_precision_invalid", "Invalid time precision")
    if type(hour) is not int or not (0 <= hour <= 23):
        raise EngineInputError(
            "hour_invalid", "Hour must be an integer between 0 and 23"
        )
    if (precision == "hour" and minute is not None) or (
        precision != "hour" and (type(minute) is not int or not 0 <= minute <= 59)
    ):
        raise EngineInputError(
            "minute_invalid", "Minute is incompatible with time precision"
        )

    longitude_range = birth.get("longitude_range")
    if longitude_range is not None:
        if (
            not isinstance(longitude_range, (list, tuple))
            or len(longitude_range) != 2
            or not all(_number(value) for value in longitude_range)
        ):
            raise EngineInputError("longitude_range_invalid", "Invalid longitude range")
        west, east = map(float, longitude_range)
        if not -180 <= west <= east <= 180:
            raise EngineInputError("longitude_range_invalid", "Invalid longitude range")
        if east - west >= 30:
            raise EngineInputError(
                "longitude_span_too_wide", "Choose a more specific birthplace"
            )
    if birth.get("gender") not in ("male", "female", None):
        raise EngineInputError("gender_invalid", "Invalid gender option")
    try:
        components = [birth.get(key) for key in ("year", "month", "day")]
        if any(type(value) is not int for value in components):
            raise ValueError
        date(*components)
    except ValueError:
        raise EngineInputError("validation_failed", "Invalid birth date") from None
    for field, maximum in (("latitude", 90), ("longitude", 180)):
        coordinate = birth.get(field)
        if not _number(coordinate) or not -maximum <= coordinate <= maximum:
            raise EngineInputError("place_unresolved", "Invalid birthplace coordinates")
    timezone = birth.get("timezone")
    if not isinstance(timezone, str) or not timezone:
        raise EngineInputError("place_unresolved", "An IANA timezone is required")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise EngineInputError("place_unresolved", "Unknown IANA timezone") from None


def _when(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    try:
        instant = datetime.fromisoformat(value) if isinstance(value, str) else value
        if not isinstance(instant, datetime) or instant.utcoffset() is None:
            raise ValueError
        return instant.astimezone(UTC)
    except (ValueError, OverflowError):
        raise EngineInputError(
            "validation_failed", "A timezone-aware calculation time is required"
        ) from None


def reading(birth: Mapping, when_utc=None, custom_basis=None) -> dict:
    validate_birth(birth)
    if custom_basis not in (None, "current", "natal"):
        raise EngineInputError("custom_basis_invalid", "Invalid custom basis")
    calculated_at = _when(when_utc)
    normalized = dict(birth)
    for coordinate in ("latitude", "longitude"):
        normalized[coordinate] = float(normalized[coordinate])
    if normalized.get("longitude_range") is not None:
        normalized["longitude_range"] = list(map(float, normalized["longitude_range"]))
    try:
        return engine().reading(
            normalized, when_utc=calculated_at, custom_basis=custom_basis
        )
    except (ValueError, OverflowError):
        raise EngineInputError(
            "engine_input_invalid", "The reference engine rejected validated input"
        ) from None


def _vector(values, code):
    if not isinstance(values, Mapping) or set(values) != set(ELEMENTS):
        raise EngineInputError(code, "A complete five-element vector is required")
    if not all(_number(value) and 0 <= value <= 100 for value in values.values()):
        raise EngineInputError(code, "The vector contains an invalid fraction")
    return {key: float(values[key]) for key in ELEMENTS}


def _composition(values):
    result = _vector(values, "composition_invalid")
    if abs(sum(result.values()) - 100) >= 0.01:
        raise EngineInputError(
            "composition_invalid", "Product composition must total one hundred"
        )
    return result


def _tiers(api, values):
    if (
        not isinstance(values, Mapping)
        or set(values) != set(ELEMENTS)
        or any(
            not isinstance(tier, str) or tier == "uncertain" or tier not in api.TIER_CN
            for tier in values.values()
        )
    ):
        raise EngineInputError("engine_input_invalid", "Invalid exclusion tiers")
    if sum(tier == "yong" for tier in values.values()) != 1:
        raise EngineInputError(
            "engine_input_invalid", "Exclusion tiers require one primary element"
        )
    return {key: api.TIER_CN[values[key]] for key in ELEMENTS}


def recommend_en(tiers_exclusion, demand, products) -> dict:
    api = engine()
    tier = {
        api.EL_CN[key]: value for key, value in _tiers(api, tiers_exclusion).items()
    }
    requested = _vector(demand, "engine_input_invalid")
    compositions = {
        sku: api._vec_cn(_composition(value)) for sku, value in products.items()
    }
    return api._pack3(tier, api._vec_cn(requested), compositions)


def evaluate_en(tiers_exclusion, demand, composition) -> dict:
    api = engine()
    _tiers(api, tiers_exclusion)
    return api.evaluate_en(
        tiers_exclusion,
        _vector(demand, "engine_input_invalid"),
        _composition(composition),
    )
