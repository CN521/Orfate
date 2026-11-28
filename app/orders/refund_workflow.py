"""Finish the business actions of a verified refund or Shopify cancellation."""

from app.core.errors import ApiError
from app.orders import aftersale_inventory, aftersales, packing
from app.orders.aftersale_inputs import Recovered
from app.orders.lifecycle import finish_paid_cancellation


def finish_cancel(db, job, now):
    order = db.execute(
        """
        SELECT id,paid_cancel_pending FROM orders o
        WHERE id=%s AND local_checkout AND type='normal' AND deleted_at IS NULL AND status='paid'
            AND paid_cancel_pending AND shopify_order_id=%s AND refund_minor=%s
            AND NOT EXISTS (SELECT 1 FROM shipments WHERE order_id=o.id AND shipped_at IS NOT NULL AND deleted_at IS NULL)
        FOR UPDATE OF o
    """,
        (
            job["order_id"],
            job["remote_order_id"],
            job["refunded_before_minor"] + job["amount_minor"],
        ),
    ).fetchone()
    if order is None:
        raise ApiError("order_not_cancellable")
    finish_paid_cancellation(
        db,
        order,
        now,
        job["refunded_before_minor"] + job["amount_minor"],
        job["remote_refund_id"],
    )


def finish_aftersale(db, job, refund_id, now):
    row = aftersales.record(db, job["operation_key"], lock=True)
    if (
        row["id"] != job["case_id"]
        or row["order_id"] != job["order_id"]
        or row["status"] != "refund_pending"
        or not row["disposition"]
    ):
        raise ApiError("aftersale_unavailable")
    batches = [
        Recovered.model_validate(value) for value in (row["deferred_recovery"] or [])
    ]
    changes = aftersale_inventory.dispose(
        db, row, job["staff_id"], row["disposition"], batches
    )
    db.execute(
        """
        UPDATE aftersales SET status='complete',refund_minor=%s,resolution_ref=%s,deferred_recovery=NULL,
            updated_at=%s,version=version+1 WHERE id=%s
    """,
        (job["amount_minor"], refund_id, now, row["id"]),
    )
    aftersales.event(db, row["id"], "complete")
    packing.audit(
        db.connection,
        job["staff_id"],
        "refund_confirmed",
        [
            ("aftersales", row["id"], "status", "refund_pending", "complete"),
            ("aftersales", row["id"], "refund_minor", 0, job["amount_minor"]),
            *changes,
        ],
        reason="Shopify refund confirmed",
        kind="aftersales",
    )


def review_aftersale(db, case_id, now):
    changed = db.execute(
        """
        UPDATE aftersales SET status='refund_review',updated_at=%s,version=version+1
        WHERE id=%s AND status='refund_pending' AND deleted_at IS NULL
    """,
        (now, case_id),
    )
    if changed.rowcount:
        aftersales.event(db, case_id, "refund_review")
