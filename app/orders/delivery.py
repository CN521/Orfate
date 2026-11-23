import os
from datetime import UTC, datetime, timedelta

from psycopg.rows import dict_row

from app.orders.holdings import add_holding, enabled

SHIPMENT = """
    SELECT s.id AS shipment,s.shipped_at,s.delivered_at,s.delivery_confirmation_method,
           o.id AS order_pk,o.status,o.customer_id,o.holding_answer
    FROM shipments s JOIN orders o ON o.id=s.order_id
    WHERE s.local_packing AND s.shipped_at IS NOT NULL AND s.deleted_at IS NULL
      AND o.local_checkout AND o.deleted_at IS NULL AND o.status IN ('shipped','in_transit','delivered')
"""


def update_order(db, order, status, at):
    db.execute(
        """
        UPDATE orders SET status=%s,status_times=COALESCE(status_times,'{}')||jsonb_build_object(%s::text,%s::timestamptz),
            updated_at=now(),version=version+1
        WHERE id=%s
        """,
        (status, status, at, order),
    )


def apply_delivery(db, row, at, method):
    if row["delivered_at"] is not None:
        if row["delivery_confirmation_method"] == "fallback" and method == "carrier":
            db.execute(
                "UPDATE shipments SET delivery_confirmation_method='carrier',updated_at=now(),version=version+1 WHERE id=%s",
                (row["shipment"],),
            )
        return
    delivered = max(row["shipped_at"], at)
    db.execute(
        """
        UPDATE shipments SET delivered_at=%s,delivery_confirmation_method=%s,updated_at=now(),version=version+1
        WHERE id=%s
        """,
        (delivered, method, row["shipment"]),
    )
    if (
        row["status"] != "delivered"
        and not db.execute(
            """
        SELECT 1 FROM shipments WHERE order_id=%s AND local_packing AND shipped_at IS NOT NULL
          AND deleted_at IS NULL AND delivered_at IS NULL
        """,
            (row["order_pk"],),
        ).fetchone()
    ):
        update_order(db, row["order_pk"], "delivered", delivered)
    if not row["holding_answer"] or row["customer_id"] is None:
        return
    items = db.execute(
        """
        SELECT p.id FROM order_items i
        JOIN pieces p ON p.id=i.piece_id AND p.status IN ('sold','held','released') AND p.deleted_at IS NULL
        JOIN piece_cards c ON c.id=p.current_card_id AND c.piece_id=p.id AND c.shipment_id=%s
            AND c.status='active' AND c.deleted_at IS NULL
        JOIN customers owner ON owner.id=%s AND owner.status='active' AND owner.deleted_at IS NULL
        WHERE i.order_id=%s AND i.deleted_at IS NULL AND NOT i.is_gift
            AND NOT EXISTS (SELECT 1 FROM holdings h WHERE h.piece_id=p.id
                              AND h.owner_customer_id=owner.id AND h.shipment_id=c.shipment_id)
        ORDER BY p.id FOR UPDATE OF p
        """,
        (row["shipment"], row["customer_id"], row["order_pk"]),
    ).fetchall()
    for item in items:
        add_holding(
            db, row["customer_id"], item["id"], row["shipment"], "purchase", delivered
        )


def carrier_update(connection, resource, status):
    if not enabled() or not resource or status not in {"in_transit", "delivered"}:
        return "deferred"
    with connection.connection.driver_connection.cursor(row_factory=dict_row) as db:
        row = db.execute(
            SHIPMENT + " AND s.shopify_fulfillment_id=%s FOR UPDATE OF o", (resource,)
        ).fetchone()
        if not row:
            return "deferred"
        now = datetime.now(UTC)
        if status == "delivered":
            apply_delivery(db, row, now, "carrier")
        elif row["status"] == "shipped" and row["delivered_at"] is None:
            update_order(db, row["order_pk"], "in_transit", max(row["shipped_at"], now))
    return "processed"


def fallback_days():
    days = int(os.environ.get("ORFATE_LOCAL_DELIVERY_FALLBACK_DAYS", "14"))
    if not 1 <= days <= 120:
        raise ValueError("Invalid local delivery fallback days")
    return days


def due_deliveries(connection, now, days, *, batch=50):
    cutoff = now - timedelta(days=days)
    with connection.connection.driver_connection.cursor(row_factory=dict_row) as db:
        rows = db.execute(
            SHIPMENT
            + """
              AND s.delivered_at IS NULL AND s.shipped_at<=%s
            ORDER BY s.shipped_at,o.id LIMIT %s FOR UPDATE OF o SKIP LOCKED
            """,
            (cutoff, batch),
        ).fetchall()
        for row in rows:
            apply_delivery(db, row, max(row["shipped_at"], now), "fallback")
    return len(rows)
