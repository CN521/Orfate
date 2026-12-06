"""First-release order and sales summary routes (record/display only, zero profit calculation)."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.admin.procurement_routes import access
from app.admin.routes import Auth, Staff

router = APIRouter(prefix="/admin/v1/sales")


@router.get("/orders")
def sales_orders(
    auth: Auth,
    user: Staff,
    from_date: date | None = None,
    to_date: date | None = None,
    status: Literal[
        "all",
        "pending_payment",
        "paid",
        "shipped",
        "in_transit",
        "delivered",
        "cancelled",
    ] = "all",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
):
    access(auth, user, "analytics")
    clauses = ["o.deleted_at IS NULL"]
    params: list = []
    if from_date is not None:
        clauses.append("o.created_at >= %s::date")
        params.append(from_date.isoformat())
    if to_date is not None:
        clauses.append("o.created_at < (%s::date + INTERVAL '1 day')")
        params.append(to_date.isoformat())
    if status != "all":
        clauses.append("o.status = %s")
        params.append(status)
    where = " AND ".join(clauses)

    with auth.connect() as connection:
        summary = connection.execute(
            f"""
            WITH filtered AS (
                SELECT o.id, o.status, o.currency, o.subtotal_minor, o.discount_minor,
                       o.shipping_minor, o.tax_minor, o.total_minor,
                       COALESCE((
                           SELECT sum(r.amount_minor)
                           FROM shopify_refund_requests r
                           WHERE r.order_id = o.id AND r.state = 'succeeded'
                       ), 0)::bigint AS refunded_minor
                FROM orders o
                WHERE {where}
            )
            SELECT currency,
                   count(*)::int AS order_count,
                   count(*) FILTER (
                       WHERE status IN ('paid', 'shipped', 'in_transit', 'delivered')
                   )::int AS paid_order_count,
                   count(*) FILTER (WHERE status = 'cancelled')::int AS cancelled_order_count,
                   COALESCE(sum(subtotal_minor), 0)::bigint AS subtotal_minor,
                   COALESCE(sum(discount_minor), 0)::bigint AS discount_minor,
                   COALESCE(sum(shipping_minor), 0)::bigint AS shipping_minor,
                   COALESCE(sum(tax_minor), 0)::bigint AS tax_minor,
                   COALESCE(sum(total_minor), 0)::bigint AS total_minor,
                   COALESCE(sum(refunded_minor), 0)::bigint AS refunded_minor,
                   COALESCE(sum(total_minor - refunded_minor), 0)::bigint AS net_collected_minor
            FROM filtered
            GROUP BY currency
            ORDER BY currency
            """,
            params,
        ).fetchall()

        orders = connection.execute(
            f"""
            SELECT o.order_no, o.group_no, o.type, o.status, o.currency,
                   o.subtotal_minor, o.discount_minor, o.shipping_minor,
                   o.tax_minor, o.total_minor, o.shopify_order_id, o.created_at,
                   (SELECT count(*)::int FROM order_items i
                    WHERE i.order_id = o.id AND i.deleted_at IS NULL) AS item_count,
                   COALESCE((
                       SELECT sum(r.amount_minor)
                       FROM shopify_refund_requests r
                       WHERE r.order_id = o.id AND r.state = 'succeeded'
                   ), 0)::bigint AS refunded_minor
            FROM orders o
            WHERE {where}
            ORDER BY o.id DESC
            LIMIT %s
            """,
            [*params, limit],
        ).fetchall()

    return {"summary": summary, "orders": orders}
