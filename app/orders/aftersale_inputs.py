from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Path, Query
from pydantic import BaseModel, ConfigDict, Field

from app.orders.aftersale_media import VIDEO_LIMIT

CASE_PATTERN = r"^AS-[A-F0-9]{32}$"
ORDER_PATTERN = r"^OF-[A-F0-9]{32}$"
TRACK_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9 ._/-]{0,99}$"
CaseNo = Annotated[str, Path(pattern=CASE_PATTERN)]
Ticket = Annotated[str, Query(pattern=r"^[A-Za-z0-9_-]{60,512}$")]
Cursor = Annotated[int | None, Query(gt=0, le=2**63 - 1)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Evidence(Input):
    mime: Literal["image/jpeg", "image/png", "video/mp4"]
    content: str = Field(min_length=4, max_length=4 * ((VIDEO_LIMIT + 2) // 3))


class Application(Input):
    order_no: str = Field(pattern=ORDER_PATTERN)
    item_id: int = Field(strict=True, gt=0)
    type: Literal["return", "exchange", "repair", "shipping_issue", "custom"]
    reason: str = Field(min_length=3, max_length=1200)
    evidence: list[Evidence] = Field(default_factory=list, max_length=4)


class Recovered(Input):
    batch_id: int = Field(strict=True, gt=0)
    quantity: Decimal = Field(gt=0, le=10000, decimal_places=6)


class Decision(Input):
    version: int = Field(strict=True, gt=0)
    action: Literal[
        "approve",
        "reject",
        "label",
        "receive",
        "inspect",
        "dispose",
        "complete",
        "resolve_shipping",
    ]
    note: str | None = Field(default=None, max_length=1200)
    carrier: str | None = Field(
        default=None, min_length=1, max_length=80, pattern=r"^[^\p{Cc}]+$"
    )
    tracking: str | None = Field(default=None, pattern=TRACK_PATTERN)
    disposition: (
        Literal["resellable", "repaired_resellable", "dismantle", "writeoff"] | None
    ) = None
    repaired: bool = False
    recovered: list[Recovered] = Field(default_factory=list, max_length=20)
    shipping_resolution: Literal["resolved", "refund"] | None = None
