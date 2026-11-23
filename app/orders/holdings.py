import os

from app.core.errors import ApiError


def enabled():
    return os.environ.get("ORFATE_LOCAL_HOLDINGS_ENABLED") == "true"


def lock_piece(db, piece):
    if not db.execute(
        "SELECT public.lock_holding_piece(%s) AS locked", (piece,)
    ).fetchone()["locked"]:
        raise ApiError("not_found")


def active_holding(db, piece):
    return db.execute(
        """
        SELECT id,owner_customer_id FROM holdings
        WHERE piece_id=%s AND ended_at IS NULL AND deleted_at IS NULL
        """,
        (piece,),
    ).fetchone()


def add_holding(db, owner, piece, shipment, source, now, *, notify=False):
    lock_piece(db, piece)
    created = db.execute(
        """
        INSERT INTO holdings(piece_id,owner_customer_id,shipment_id,source,started_at)
        VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT (piece_id) WHERE ended_at IS NULL DO NOTHING RETURNING id
        """,
        (piece, owner, shipment, source, now),
    ).fetchone()
    if created:
        db.execute("SELECT public.sync_holding_piece(%s,%s)", (piece, owner))
        return "held"
    existing = active_holding(db, piece)
    if existing and existing["owner_customer_id"] == owner:
        return "held"
    if existing and notify:
        db.execute("SELECT public.notify_holding_conflict(%s)", (existing["id"],))
    return "already_held"


def remove_holding(db, owner, holding_id, now):
    owned = db.execute(
        "SELECT piece_id,ended_at FROM holdings WHERE id=%s AND owner_customer_id=%s AND deleted_at IS NULL",
        (holding_id, owner),
    ).fetchone()
    if not owned:
        raise ApiError("not_found")
    if owned["ended_at"] is not None:
        return
    lock_piece(db, owned["piece_id"])
    db.execute(
        """
        UPDATE holdings SET ended_at=GREATEST(started_at,%s),updated_at=%s,version=version+1
        WHERE id=%s AND owner_customer_id=%s AND ended_at IS NULL
        """,
        (now, now, holding_id, owner),
    )
    db.execute("SELECT public.sync_holding_piece(%s,%s)", (owned["piece_id"], owner))
