import os
from dataclasses import dataclass
from datetime import UTC, datetime

from psycopg.rows import dict_row

from app.core.errors import ApiError
from app.shopify import fulfillment_intents, refund_intents
from app.shopify.drafts import LocalDraftTransport
from app.shopify.outbox import alert


@dataclass(frozen=True)
class ReconciledPayment:
    draft_id: str
    total_minor: int


def enabled():
    return os.environ.get("ORFATE_LOCAL_ORDERS_ENABLED") == "true"


def apply_stock(db, order, *, restock):
    return db.execute(
        "SELECT public.apply_local_order_stock(%s,%s) AS applied",
        (order["id"], restock),
    ).fetchone()["applied"]


def mark_paid(db, reference, shopify_id, now, *, reconciliation=None):
    order = db.execute(
        """
        SELECT id,status,payment_due_at,shopify_order_id,subtotal_minor,discount_minor,
               shopify_draft_order_id,total_minor,currency
        FROM orders WHERE order_no=%s AND local_checkout AND type='normal' AND deleted_at IS NULL
        FOR UPDATE
        """,
        (reference,),
    ).fetchone()
    if order is None:
        return "deferred"
    if order["shopify_order_id"] == shopify_id and order["status"] != "pending_payment":
        return "processed"
    if reconciliation is None and managed_order(db, order["id"]):
        return "conflict"
    if reconciliation is not None and (
        order["shopify_draft_order_id"] != reconciliation.draft_id
        or order["currency"] != "USD"
        or order["total_minor"] != reconciliation.total_minor
    ):
        return "conflict"
    # Serialize external IDs as well as local orders. A delivery cannot pay two orders.
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (shopify_id,))
    if (
        order["status"] != "pending_payment"
        or order["payment_due_at"] <= now
        or order["discount_minor"] != 0
        or db.execute(
            "SELECT 1 FROM orders WHERE shopify_order_id=%s", (shopify_id,)
        ).fetchone()
    ):
        return "conflict"
    units = db.execute(
        """
        SELECT count(*) AS units,count(unit_price_minor) AS priced,sum(unit_price_minor) AS subtotal
        FROM order_items WHERE order_id=%s AND deleted_at IS NULL
        """,
        (order["id"],),
    ).fetchone()
    if (
        units["units"] != units["priced"]
        or units["subtotal"] != order["subtotal_minor"]
        or not apply_stock(db, order, restock=False)
    ):
        return "conflict"
    db.execute(
        """
        UPDATE order_items SET paid_minor=unit_price_minor,version=version+1,updated_at=%s
        WHERE order_id=%s AND deleted_at IS NULL
        """,
        (now, order["id"]),
    )
    db.execute(
        """
        UPDATE orders SET status='paid',paid_at=%s,shopify_order_id=%s,payment_url_enc=NULL,
            status_times=COALESCE(status_times,'{}')||jsonb_build_object('paid',%s::timestamptz),
            updated_at=%s,version=version+1 WHERE id=%s
        """,
        (now, shopify_id, now, now, order["id"]),
    )
    return "processed"


def managed_order(db, order_id):
    return db.execute(
        "SELECT shop FROM shopify_checkout_drafts WHERE order_id=%s", (order_id,)
    ).fetchone()


def local_paid_event(connection, resource, reference, *, verify=None):
    if not enabled() or not resource or not reference:
        return "deferred"
    with connection.connection.driver_connection.cursor(row_factory=dict_row) as db:
        managed = db.execute(
            """
            SELECT d.shop,o.shopify_draft_order_id,o.shopify_order_id,o.status
            FROM shopify_checkout_drafts d JOIN orders o ON o.id=d.order_id
            WHERE o.order_no=%s AND o.deleted_at IS NULL
        """,
            (reference,),
        ).fetchone()
        payment = None
        if (
            managed
            and managed["status"] == "pending_payment"
            and verify
            and managed["shopify_draft_order_id"]
        ):
            payment = verify(
                managed["shop"], managed["shopify_draft_order_id"], resource
            )
        outcome = mark_paid(
            db, reference, resource, datetime.now(UTC), reconciliation=payment
        )
    if outcome == "conflict":
        alert(
            connection,
            "local_order_payment_conflict",
            "A local order payment needs reconciliation.",
        )
        return "deferred"
    return outcome


def record_cancellation(db, order, now, *, reason, refund=0, refund_reference=None):
    db.execute(
        """
        UPDATE orders SET status='cancelled',cancelled_at=%s,cancellation_reason=%s,
            status_times=COALESCE(status_times,'{}')||jsonb_build_object('cancelled',%s::timestamptz),
            shopify_draft_order_id=CASE WHEN paid_at IS NULL THEN NULL ELSE shopify_draft_order_id END,
            payment_url_enc=NULL,refund_minor=%s,refund_reference=%s,
            refund_at=CASE WHEN %s::text IS NOT NULL THEN %s::timestamptz END,
            updated_at=%s,version=version+1 WHERE id=%s
        """,
        (
            now,
            reason,
            now,
            refund,
            refund_reference,
            refund_reference,
            now,
            now,
            order["id"],
        ),
    )


def cancel_pending(db, order, now, reason):
    if managed_order(db, order["id"]):
        db.execute(
            """
            UPDATE orders SET draft_close_reason=%s,payment_url_enc=NULL,updated_at=%s,version=version+1
            WHERE id=%s AND status='pending_payment' AND draft_close_reason IS NULL
        """,
            (reason, now, order["id"]),
        )
        return
    LocalDraftTransport().delete(order["shopify_draft_order_id"])
    record_cancellation(db, order, now, reason=reason)


def expire_pending(connection, now, *, batch=50):
    with connection.connection.driver_connection.cursor(row_factory=dict_row) as db:
        orders = db.execute(
            """
            SELECT id,shopify_draft_order_id FROM orders
            WHERE local_checkout AND status='pending_payment' AND payment_due_at<=%s
                  AND type='normal' AND deleted_at IS NULL AND draft_close_reason IS NULL
            ORDER BY payment_due_at,id LIMIT %s FOR UPDATE SKIP LOCKED
            """,
            (now, batch),
        ).fetchall()
        for order in orders:
            cancel_pending(db, order, now, "payment_expired")
    return len(orders)


def paid_cancellation_fee(db, owner, total, now):
    try:
        free = int(os.environ.get("ORFATE_LOCAL_CANCEL_FREE_PER_MONTH", "3"))
        fee = int(os.environ.get("ORFATE_LOCAL_CANCEL_FEE_MINOR", "500"))
        if not 0 <= free <= 1000 or not 0 <= fee <= 10**8:
            raise ValueError
    except ValueError as error:
        raise ApiError("service_paused") from error
    month = now.date().replace(day=1)
    used = db.execute(
        "SELECT count FROM cancel_counters WHERE customer_id=%s AND month=%s",
        (owner, month),
    ).fetchone()
    return min(fee, total) if (used["count"] if used else 0) >= free else 0


def cancel_order(db, order, owner, now, confirmed_fee):
    if not order["local_checkout"] or order["type"] != "normal":
        raise ApiError("order_not_cancellable")
    if order["status"] == "cancelled":
        return
    if order["status"] == "pending_payment":
        cancel_pending(db, order, now, "customer_requested")
        return
    if order["paid_cancel_pending"]:
        return
    if (
        order["status"] != "paid"
        or fulfillment_intents.outstanding(db, order["id"])
        or db.execute(
            "SELECT 1 FROM shipments WHERE order_id=%s AND shipped_at IS NOT NULL AND deleted_at IS NULL",
            (order["id"],),
        ).fetchone()
    ):
        raise ApiError("order_not_cancellable")
    managed = managed_order(db, order["id"])
    if managed and (not refund_intents.enabled() or order["refund_minor"]):
        raise ApiError("order_not_cancellable")
    fee = paid_cancellation_fee(db, owner, order["total_minor"], now)
    if fee and fee != confirmed_fee:
        raise ApiError(
            "cancel_fee_required", {"fee_minor": fee, "currency": order["currency"]}
        )
    refund = order["total_minor"] - fee
    if managed:
        try:
            refund_intents.enqueue_intent(
                db,
                order["id"],
                "paid-cancel",
                refund,
                shop=managed["shop"],
                purpose="cancel",
            )
        except ValueError as error:
            raise ApiError("order_not_cancellable") from error
        db.execute(
            """
            UPDATE orders SET paid_cancel_pending=true,updated_at=%s,version=version+1 WHERE id=%s
        """,
            (now, order["id"]),
        )
    else:
        reference = LocalDraftTransport().refund(order["shopify_order_id"], refund)
        finish_paid_cancellation(db, order, now, refund, reference)
    db.execute(
        """
        INSERT INTO cancel_counters(customer_id,month,count) VALUES (%s,%s,1)
        ON CONFLICT (customer_id,month) DO UPDATE
        SET count=cancel_counters.count+1,updated_at=%s,version=cancel_counters.version+1
        """,
        (owner, now.date().replace(day=1), now),
    )


def finish_paid_cancellation(db, order, now, refund, reference):
    if not apply_stock(db, order, restock=True):
        raise ApiError("service_paused")
    db.execute("SELECT public.release_local_packing(%s)", (order["id"],))
    record_cancellation(
        db,
        order,
        now,
        reason="customer_requested",
        refund=refund,
        refund_reference=reference,
    )
    if order["paid_cancel_pending"]:
        db.execute(
            """
            UPDATE orders SET paid_cancel_pending=false WHERE id=%s
        """,
            (order["id"],),
        )
    for table in ("gift_notices", "ecards"):
        db.execute(
            f"""
            UPDATE {table} SET status='cancelled',updated_at=%s,version=version+1
            WHERE order_item_id IN (SELECT id FROM order_items WHERE order_id=%s)
                  AND status IN ('pending','scheduled') AND deleted_at IS NULL
            """,
            (now, order["id"]),
        )
