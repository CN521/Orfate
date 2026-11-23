from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.errors import ApiError
from app.storefront.home_inputs import AddressInput

DRAFT_LINE_LIMIT = 499
CheckoutEmail = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=254,
        pattern=r"^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$",
    ),
]


class CheckoutInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuoteInput(CheckoutInput):
    email: CheckoutEmail
    address: AddressInput | None = None
    address_id: UUID | None = None
    address_assignments: list[dict] = Field(
        default_factory=list, max_length=DRAFT_LINE_LIMIT
    )
    addons: list[dict] = Field(default_factory=list, max_length=DRAFT_LINE_LIMIT)
    gift_notices: list[dict] = Field(default_factory=list, max_length=DRAFT_LINE_LIMIT)
    ecards: list[dict] = Field(default_factory=list, max_length=DRAFT_LINE_LIMIT)

    @model_validator(mode="after")
    def single_address(self):
        if (self.address is None) == (self.address_id is None):
            raise ApiError("validation_failed", {"fields": ["address"]})
        for field in ("address_assignments", "addons", "gift_notices", "ecards"):
            if getattr(self, field):
                raise ApiError(
                    "addon_rule_violation",
                    {"field": field, "reason": "feature_disabled"},
                )
        return self


class SubmitInput(CheckoutInput):
    quote_id: UUID
    recipients_confirmed: Annotated[bool, Field(strict=True)]
