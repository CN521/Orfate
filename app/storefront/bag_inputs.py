from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

MAX_QUANTITY = 2147483647
Code = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
Units = Annotated[int, Field(strict=True, ge=1, le=MAX_QUANTITY)]
Profile = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Variant = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,23}$")]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AddItem(Input):
    variant_id: Variant
    product_code: Code
    quantity: Units = 1
    profile_id: Profile | None = None


class ChangeItem(Input):
    id: UUID
    quantity: Units | None = None
    profile_id: Profile | None = None
    move_quantity: Units | None = None


class RecipientInput(Input):
    profile_id: Profile | None


class MoveFavorite(RecipientInput):
    id: UUID


class SaveFavorite(RecipientInput):
    product_code: Code
    saved: Annotated[bool, Field(strict=True)]


class RemoveLine(Input):
    id: UUID
