"""Refresh persisted current demand without overwriting historical readings."""

from datetime import timedelta

from app.algorithms.engine_adapter import EngineInputError, reading
from app.core.errors import ApiError
from app.storefront import readings_store as store

DELAY = timedelta(minutes=5)
CLAUSE = """
    FROM profiles p JOIN births b ON b.profile_id=p.id
    JOIN customers c ON c.id=p.owner_customer_id AND c.status='active' AND c.deleted_at IS NULL
    JOIN readings r ON r.profile_id=p.id AND r.is_current
    WHERE p.source='local' AND p.linked_share_id IS NULL AND p.deleted_at IS NULL
"""
DUE = (
    """
    SELECT p.id,p.is_self,p.profile_no,r.id AS reading_id,r.valid_until,b.birth_enc
"""
    + CLAUSE
    + """
    AND r.valid_until<=%s ORDER BY r.valid_until,r.id
"""
)


def refresh(db, crypto, profile_id, now, calculate=reading, *, on_read=False):
    profile = db.execute(
        """
        SELECT id FROM profiles WHERE id=%s AND deleted_at IS NULL AND source='local'
        FOR UPDATE
        """,
        (profile_id,),
    ).fetchone()
    if not profile:
        return None
    row = db.execute(
        """
        SELECT p.id,p.profile_no,p.is_self,r.id AS reading_id,r.valid_until,b.birth_enc
        """
        + CLAUSE
        + " AND p.id=%s",
        (profile_id,),
    ).fetchone()
    if (
        not row
        or row["valid_until"] is None
        or row["valid_until"] + (timedelta(0) if on_read else DELAY) > now
    ):
        return None

    # After an outage, step through the reference engine's validity windows.
    # Only the final period is persisted, so old periods never become the current view.
    boundary = row["valid_until"]
    inputs = store.decrypt_birth(crypto, row)["resolved"]
    result = None
    for _ in range(12):
        target = boundary + DELAY
        try:
            result = calculate(inputs, target)
        except EngineInputError as error:
            raise ApiError(error.code) from error
        current = result["current_demand"]
        if current is None:
            break
        next_boundary = store.validity(current["valid_until"])
        if next_boundary <= boundary:
            raise ApiError("engine_input_invalid")
        if next_boundary > now:
            break
        if not on_read and next_boundary + DELAY > now:
            return None
        boundary = next_boundary
    else:
        raise ApiError("engine_input_invalid")
    store.retire_reading(db, row, now)
    return store.store_reading(
        db, crypto, result, row, now, for_self=row["is_self"], when=target
    )


def backlog(db, now):
    return [
        row["id"] for row in db.execute(DUE + " LIMIT 100", (now - DELAY,)).fetchall()
    ]


def refresh_customer(db, crypto, owner, now, calculate):
    due = db.execute(
        "SELECT p.id"
        + CLAUSE
        + " AND p.owner_customer_id=%s AND r.valid_until<=%s ORDER BY p.id",
        (owner, now),
    ).fetchall()
    for row in due:
        refresh(db, crypto, row["id"], now, calculate, on_read=True)
