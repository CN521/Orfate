from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints


def printable(value):
    if not value.isprintable():
        raise ValueError("Use printable text")
    return value


def text(maximum):
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=maximum)


Name = Annotated[str, text(64), AfterValidator(printable)]
Tag = Annotated[str, text(12), AfterValidator(printable)]
AddressLine = Annotated[str, text(120), AfterValidator(printable)]
Place = Annotated[str, text(100), AfterValidator(printable)]


class HomeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProfileChanges(HomeInput):
    remark: Name | None = None
    relation_tag: Tag | None = None
    group_id: UUID | None = None
    reminder_birthday: Annotated[bool, Field(strict=True)] = False
    reminder_change: Annotated[bool, Field(strict=True)] = False


class GroupCreate(HomeInput):
    name: Name


class GroupChanges(HomeInput):
    name: Name | None = None
    sort_order: Annotated[int, Field(strict=True, ge=0, le=2147483647)] | None = None


class AddressInput(HomeInput):
    label: Name
    recipient: Place
    line1: AddressLine
    line2: AddressLine | None = None
    city: Place
    state: Place | None = None
    postal_code: Annotated[str, text(20), AfterValidator(printable)]
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    phone: (
        Annotated[str, StringConstraints(pattern=r"^\+?[0-9() .-]{5,30}$")] | None
    ) = None


class Channels(HomeInput):
    email: Annotated[bool, Field(strict=True)] = False
    sms: Annotated[bool, Field(strict=True)] = False


class NotificationChanges(HomeInput):
    element_changes: Channels = Field(default_factory=Channels)
    new_pieces: Channels = Field(default_factory=Channels)
    promotions: Channels = Field(default_factory=Channels)


class PreferencesChanges(HomeInput):
    notifications: NotificationChanges | None = None
    palette: Literal["element", "original"] | None = None
    appearance: Literal["system", "light", "dark"] | None = None
    view: Literal["grid", "list"] | None = None
    grouped: Annotated[bool, Field(strict=True)] | None = None


class Empty(HomeInput):
    pass
