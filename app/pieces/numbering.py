from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError
from sqlalchemy import text

from app.core.errors import ApiError

NUMBERING_KEY = "pieces.numbering"
MAX_NUMBER = 999_999_999_999_999
INITIAL_STATE = "allocated"
PieceNumber = Annotated[
    str, Field(pattern=r"^[A-Z][A-Z0-9]{0,15}(?:-[0-9]{1,19})?-[0-9]{1,15}$")
]


class Numbering(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prefix: str = Field(default="OF", pattern=r"^[A-Z][A-Z0-9]{0,15}$")
    by_product: StrictBool = False
    start_at: int = Field(default=1, strict=True, ge=1, le=MAX_NUMBER)

    def namespace(self, product_id):
        if self.by_product:
            return f"{self.prefix}:product:{product_id}", f"{self.prefix}-{product_id}"
        # The default continues the counter created by C3.
        scope = "global" if self.prefix == "OF" else f"{self.prefix}:global"
        return scope, self.prefix


def get_numbering(connection, *, lock=False):
    row = (
        connection.execute(
            text(
                "SELECT id,version,value FROM settings WHERE setting_key=:key AND deleted_at IS NULL"
                + (" FOR SHARE" if lock else "")
            ),
            {"key": NUMBERING_KEY},
        )
        .mappings()
        .first()
    )
    if not row:
        raise ApiError("service_paused", {"message": "作品编号参数尚未初始化。"})
    try:
        return row, Numbering.model_validate(row["value"])
    except ValidationError as error:
        raise ApiError("service_paused", {"message": "作品编号参数无效。"}) from error


def allocate(unit, batch, quantity):
    _, config = get_numbering(unit.connection, lock=True)
    scope, label = config.namespace(batch["product_id"])
    if scope == "global" and config.start_at != 1:
        unit.connection.execute(
            text("""
            UPDATE piece_number_counters SET next_number=:start WHERE scope='global' AND next_number=1
        """),
            {"start": config.start_at},
        )
    if not unit.connection.scalar(
        text("SELECT 1 FROM piece_number_counters WHERE scope=:scope"), {"scope": scope}
    ):
        # Imported pieces can predate their counter. Start after the largest matching suffix.
        unit.connection.execute(
            text("""
            INSERT INTO piece_number_counters(scope,next_number)
            SELECT :scope,GREATEST(:start,COALESCE(max(substring(piece_no FROM :pattern)::bigint),0)+1)
            FROM pieces WHERE piece_no LIKE :prefix
            ON CONFLICT(scope) DO NOTHING
        """),
            {
                "scope": scope,
                "start": config.start_at,
                "prefix": label + "-%",
                "pattern": f"^{label}-([0-9]{{1,15}})$",
            },
        )
    after = unit.connection.scalar(
        text("""
        UPDATE piece_number_counters SET next_number=next_number+:quantity
        WHERE scope=:scope AND next_number<=:maximum-:quantity+1 RETURNING next_number
    """),
        {"scope": scope, "quantity": quantity, "maximum": MAX_NUMBER},
    )
    if after is None:
        raise ApiError(
            "operation_conflict", {"message": "当前作品编号已用尽，请设置新前缀。"}
        )
    table = unit.service.tables["pieces"]
    numbers = []
    for number in range(after - quantity, after):
        code = f"{label}-{number:08d}"
        unit.create(
            table,
            {
                "piece_no": code,
                "product_id": batch["product_id"],
                "product_batch_id": batch["id"],
                "status": INITIAL_STATE,
            },
        )
        numbers.append(code)
    return numbers
