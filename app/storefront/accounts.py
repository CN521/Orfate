import hashlib
import os
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import uuid4

import psycopg
from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, field_validator

from app.core.errors import ApiError
from app.shopify.routes import proxy_identity
from app.storefront.order_views import claim_local_orders

router = APIRouter(prefix="/proxy/v1")
CHANGE_LIMIT = 3
FIELDS = ("display_name", "handle")
HANDLE = re.compile(r"[A-Za-z0-9._]{3,20}")
KEY = Annotated[
    str, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9._:-]{1,128}$")
]


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = None
    handle: str | None = None

    @field_validator("display_name")
    @classmethod
    def check_name(cls, value):
        name = value.strip() if value is not None else ""
        if not 1 <= len(name) <= 64 or not name.isprintable():
            raise ValueError("Invalid display name")
        return name

    @field_validator("handle")
    @classmethod
    def check_handle(cls, value):
        if value is None or not HANDLE.fullmatch(value):
            raise ValueError("Invalid custom ID")
        return value


async def signed_customer(
    customer: Annotated[str | None, Depends(proxy_identity)],
) -> str:
    if os.environ.get("ORFATE_STOREFRONT_ACCOUNTS_ENABLED") != "true":
        raise ApiError("service_paused")
    if customer is None:
        raise ApiError("login_required")
    return customer


def connect():
    url = os.environ.get("ORFATE_STOREFRONT_DATABASE_URL")
    if not url:
        raise ApiError("service_paused")
    return psycopg.connect(
        url.replace("postgresql+psycopg://", "postgresql://", 1),
        row_factory=dict_row,
        connect_timeout=5,
    )


def lock_customer(connection, shopify_id):
    statement = """
        SELECT id, status, deleted_at, display_name, handle, onboarded_at
        FROM customers WHERE shopify_customer_id=%s FOR UPDATE
    """
    row = connection.execute(statement, (shopify_id,)).fetchone()
    if row is None:
        connection.execute(
            """
            INSERT INTO customers (orfate_customer_id,shopify_customer_id,status,last_login_at)
            VALUES (%s,%s,'active',CURRENT_TIMESTAMP)
            ON CONFLICT (shopify_customer_id) DO NOTHING
            """,
            (f"cus_{uuid4().hex}", shopify_id),
        )
        row = connection.execute(statement, (shopify_id,)).fetchone()
    if row["deleted_at"] is not None or row["status"] != "active":
        raise ApiError("forbidden")
    return row


def remaining_changes(connection, customer_id, now):
    start = datetime(now.year, 1, 1, tzinfo=UTC)
    end = datetime(now.year + 1, 1, 1, tzinfo=UTC)
    counts = connection.execute(
        """
        SELECT field,count(*) AS used
        FROM customer_name_changes WHERE customer_id=%s AND changed_at>=%s AND changed_at<%s
        GROUP BY field
        """,
        (customer_id, start, end),
    )
    remaining = dict.fromkeys(FIELDS, CHANGE_LIMIT)
    for row in counts:
        if row["field"] in remaining:
            remaining[row["field"]] = max(0, CHANGE_LIMIT - row["used"])
    return remaining


def profile(row, remaining):
    return {
        "display_name": row["display_name"],
        "handle": row["handle"],
        "complete": row["onboarded_at"] is not None
        and all(row[field] for field in FIELDS),
        "remaining_changes": remaining,
    }


def update_profile(connection, row, values, now):
    remaining = remaining_changes(connection, row["id"], now)
    complete = profile(row, remaining)["complete"]
    new_values = {field: values.get(field, row[field]) for field in FIELDS}
    if not complete and not all(new_values.values()):
        raise ApiError("profile_incomplete")
    changed = [field for field in FIELDS if new_values[field] != row[field]]
    for field in changed:
        if complete and remaining[field] == 0:
            raise ApiError("name_change_limit", {"field": field})
    if changed or not complete:
        try:
            connection.execute(
                """
                UPDATE customers SET display_name=%s,handle=%s,
                    onboarded_at=COALESCE(onboarded_at,%s),updated_at=%s,version=version+1
                WHERE id=%s
                """,
                (new_values["display_name"], new_values["handle"], now, now, row["id"]),
            )
        except psycopg.errors.UniqueViolation as error:
            if error.diag.constraint_name != "customers_handle_key":
                raise
            raise ApiError("handle_taken", {"field": "handle"}) from error
    if complete:
        for field in changed:
            connection.execute(
                """
                INSERT INTO customer_name_changes (customer_id,field,old_value,new_value,changed_at)
                VALUES (%s,%s,%s,%s,%s)
                """,
                (row["id"], field, row[field], new_values[field], now),
            )
            remaining[field] -= 1
    return profile(
        {**row, **new_values, "onboarded_at": row["onboarded_at"] or now}, remaining
    )


@router.get("/me")
def read_account(customer: Annotated[str, Depends(signed_customer)]):
    with connect() as connection:
        row = lock_customer(connection, customer)
        now = datetime.now(UTC)
        claim_local_orders(connection, customer, row["id"], now)
        connection.execute(
            "UPDATE customers SET last_login_at=%s WHERE id=%s", (now, row["id"])
        )
        result = profile(row, remaining_changes(connection, row["id"], now))
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@router.patch("/me")
def write_account(
    customer: Annotated[str, Depends(signed_customer)],
    patch: ProfilePatch,
    request_key: KEY,
):
    values = patch.model_dump(exclude_unset=True)
    if not values:
        raise ApiError("validation_failed", {"fields": list(FIELDS)})
    fingerprint = hashlib.sha256(
        patch.model_dump_json(exclude_unset=True).encode()
    ).digest()
    with connect() as connection:
        row = lock_customer(connection, customer)
        now = datetime.now(UTC)
        connection.execute(
            "DELETE FROM customer_profile_requests WHERE customer_id=%s AND expires_at<=%s",
            (row["id"], now),
        )
        previous = connection.execute(
            """
            SELECT fingerprint,result FROM customer_profile_requests
            WHERE customer_id=%s AND request_key=%s
            """,
            (row["id"], request_key),
        ).fetchone()
        if previous is None:
            result = update_profile(connection, row, values, now)
            connection.execute(
                "INSERT INTO customer_profile_requests VALUES (%s,%s,%s,%s,%s)",
                (
                    row["id"],
                    request_key,
                    fingerprint,
                    Jsonb(result),
                    now + timedelta(hours=24),
                ),
            )
        else:
            if previous["fingerprint"] != fingerprint:
                raise ApiError("idempotency_conflict")
            result = previous["result"]
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


class DeleteAccountInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: Literal[True]


@router.delete("/me")
def delete_account(
    customer: Annotated[str, Depends(signed_customer)],
    body: DeleteAccountInput,
    request_key: KEY,
):
    del body, request_key
    with connect() as connection:
        row = connection.execute(
            """
            SELECT id, status, deleted_at
            FROM customers WHERE shopify_customer_id=%s FOR UPDATE
            """,
            (customer,),
        ).fetchone()
        if row is None or row["deleted_at"] is not None or row["status"] != "active":
            raise ApiError("not_found")
        retained = connection.execute(
            "SELECT public.delete_customer_account(%s, 'customer', NULL, 'customer_self_delete')",
            (row["id"],),
        ).fetchone()
        count = next(iter(retained.values()))
        if count < 0:
            raise ApiError("not_found")
    return JSONResponse(
        {"deleted": True, "orders_retained_anonymized": int(count)},
        headers={"Cache-Control": "no-store"},
    )
