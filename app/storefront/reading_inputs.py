from datetime import UTC, date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.algorithms.engine_adapter import EngineInputError, validate_birth
from app.core.errors import ApiError

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]
Code = Annotated[str, StringConstraints(min_length=1, max_length=32)]
Tag = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)
]

# Fixed local test geography. Live search must use the D30 provider.
PLACES = {
    "us-new-york": (
        "US",
        "New York",
        "America/New_York",
        40.7128,
        -74.0060,
        None,
        None,
    ),
    "us-los-angeles": (
        "US",
        "Los Angeles",
        "America/Los_Angeles",
        34.0522,
        -118.2437,
        None,
        None,
    ),
    "us-los-angeles-downtown": (
        "US",
        "Downtown Los Angeles",
        "America/Los_Angeles",
        34.0407,
        -118.2468,
        "us-los-angeles",
        None,
    ),
    "gb-london": ("GB", "London", "Europe/London", 51.5072, -0.1276, None, None),
    "hk-hong-kong": (
        "HK",
        "Hong Kong",
        "Asia/Hong_Kong",
        22.3193,
        114.1694,
        None,
        None,
    ),
    "cn-beijing": (
        "CN",
        "Beijing",
        "Asia/Shanghai",
        39.9042,
        116.4074,
        None,
        (115.42, 117.51),
    ),
    "cn-beijing-dongcheng": (
        "CN",
        "Dongcheng, Beijing",
        "Asia/Shanghai",
        39.9284,
        116.4161,
        "cn-beijing",
        None,
    ),
}
ALIASES = {
    "us-new-york": ("nyc", "纽约"),
    "us-los-angeles": ("la", "洛杉矶"),
    "hk-hong-kong": ("香港",),
    "cn-beijing": ("北京", "peking"),
    "gb-london": ("伦敦",),
}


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


def place_results(query, country, parent):
    term = query.strip().casefold()
    return [
        {
            "id": key,
            "label": label,
            "country": code,
            "district_available": any(item[5] == key for item in PLACES.values()),
        }
        for key, (code, label, _, _, _, district_of, _) in PLACES.items()
        if parent == district_of
        and (country is None or code == country)
        and any(term in name.casefold() for name in (label, *ALIASES.get(key, ())))
    ][:12]


def now_utc():
    return datetime.now(UTC)
