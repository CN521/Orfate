"""Read-only audit of the order facts required for historical sales reporting."""

import json
import os

import psycopg
from psycopg.rows import dict_row

CHECK = """
WITH units AS (
    SELECT order_id,count(*) AS quantity,count(unit_price_minor) AS priced,
           count(paid_minor) AS paid,sum(paid_minor) AS paid_total,
           bool_or(is_gift AND for_profile_id IS NULL) AS missing_recipient
    FROM order_items WHERE deleted_at IS NULL GROUP BY order_id
), checks AS (
    SELECT o.order_no, array_remove(ARRAY[
        CASE WHEN o.customer_id IS NULL AND o.checkout_email_hash IS NULL THEN 'guest_checkout_email' END,
        CASE WHEN o.subtotal_minor<0 OR o.shipping_minor<0 OR o.tax_minor<0 OR o.discount_minor<0
               OR o.total_minor<>o.subtotal_minor+o.shipping_minor+o.tax_minor-o.discount_minor THEN 'totals' END,
        CASE WHEN u.quantity IS NULL OR u.priced<>u.quantity THEN 'line_prices' END,
        CASE WHEN u.missing_recipient THEN 'gift_recipient' END,
        CASE WHEN o.status IN ('paid','in_production','finished_pending_confirm','shipped','in_transit','delivered')
               AND o.paid_at IS NULL THEN 'payment_time' END,
        CASE WHEN o.paid_at IS NOT NULL AND (o.shopify_order_id IS NULL OR u.paid IS DISTINCT FROM u.quantity
               OR u.paid_total IS DISTINCT FROM o.subtotal_minor-o.discount_minor) THEN 'paid_lines' END,
        CASE WHEN o.status='cancelled' AND (o.cancelled_at IS NULL OR o.cancellation_reason IS NULL)
               THEN 'cancellation' END,
        CASE WHEN o.status='cancelled' AND o.paid_at IS NOT NULL AND
               (o.refund_at IS NULL OR o.refund_reference IS NULL) THEN 'refund' END,
        CASE WHEN o.refund_minor>o.total_minor OR (o.refund_minor>0 AND
               (o.refund_at IS NULL OR o.refund_reference IS NULL)) THEN 'refund_amount' END
    ], NULL) AS missing
    FROM orders o LEFT JOIN units u ON u.order_id=o.id WHERE o.deleted_at IS NULL
)
SELECT order_no,missing FROM checks WHERE cardinality(missing)>0 ORDER BY order_no
"""


def findings(db):
    db.execute("SET TRANSACTION READ ONLY")
    return db.execute(CHECK).fetchall()


def main():
    url = os.environ["ORFATE_WORKER_DATABASE_URL"].replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    with psycopg.connect(url, row_factory=dict_row) as db:
        rows = findings(db)
    print(json.dumps(rows, ensure_ascii=False))
    return int(bool(rows))


if __name__ == "__main__":
    raise SystemExit(main())
