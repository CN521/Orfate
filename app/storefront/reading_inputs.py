from datetime import UTC, date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.algorithms.engine_adapter import EngineInputError, validate_birth
from app.core.errors import ApiError
from app.storefront.places_data import GLOBAL_ALIASES, GLOBAL_PLACES

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
Code = Annotated[str, StringConstraints(min_length=1, max_length=32)]
Tag = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)
]

# Offline global cities, districts, and IANA timezone catalog (D30 zero-leakage provider).
PLACES = GLOBAL_PLACES
ALIASES = GLOBAL_ALIASES


class Birth(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    year: int
    month: int
    day: int
    time_precision: Literal["exact", "approx", "hour", "unknown"]
    hour: int | None = None
    minute: int | None = None
    place_id: Text
    gender: Literal["female", "male"] | None = None

    def engine_input(self, now):
        if self.time_precision == "unknown":
            raise ApiError("time_unknown")
        place = PLACES.get(self.place_id)
        if place is None:
            raise ApiError("place_unresolved")
        _, _, zone, latitude, longitude, _, bounds = place
        try:
            day = date(self.year, self.month, self.day)
            if day > now.astimezone(ZoneInfo(zone)).date():
                raise ValueError
        except ValueError as error:
            raise ApiError("validation_failed", {"fields": ["birth"]}) from error
        values = self.model_dump(exclude={"place_id"})
        values.update(
            timezone=zone,
            latitude=latitude,
            longitude=longitude,
            longitude_range=list(bounds) if bounds else None,
        )
        try:
            validate_birth(values)
        except EngineInputError as error:
            raise ApiError(error.code) from error
        return values


class ReadingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    birth: Birth
    subject: Literal["self", "other"] = "self"
    name: Text | None = None
    relation: Tag | None = None
    authorized: bool = False
    duplicate_action: Literal["view", "update", "create"] | None = None
    profile_id: Text | None = None
    lang: Literal["en", "zh"] = "en"

    @model_validator(mode="after")
    def validate_subject(self):
        if self.subject == "other" and (not self.name or not self.authorized):
            raise ValueError("A name and permission are required")
        if any(
            value is not None and not value.isprintable()
            for value in (self.name, self.relation)
        ):
            raise ValueError("Invalid name or relation")
        if self.duplicate_action in ("view", "update") and not self.profile_id:
            raise ValueError("Choose an existing profile")
        return self


class ClaimInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    guest_code: Code
    subject: Literal["self", "other"] | None = None
    name: Text | None = None
    confirm_replace: bool = False


_PARENTS_WITH_DISTRICTS = frozenset(
    item[5] for item in PLACES.values() if item[5] is not None
)


def place_results(query, country, parent):
    term = query.strip().casefold()
    matches: list[tuple[int, int, dict]] = []
    for index, (key, (code, label, _, _, _, district_of, _)) in enumerate(
        PLACES.items()
    ):
        if parent != district_of or (country is not None and code != country):
            continue
        names = tuple(name.casefold() for name in (label, *ALIASES.get(key, ())))
        if not term or any(name == term for name in names):
            rank = 0
        elif any(name.startswith(term) for name in names):
            rank = 1
        elif any(term in name for name in names):
            rank = 2
        else:
            continue
        matches.append(
            (
                rank,
                index,
                {
                    "id": key,
                    "label": label,
                    "country": code,
                    "district_available": key in _PARENTS_WITH_DISTRICTS,
                },
            )
        )
    matches.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in matches[:12]]


def now_utc():
    return datetime.now(UTC)
