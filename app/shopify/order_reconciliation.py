"""Recover a locally linked payment from Shopify's read-only order data."""

import os
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from psycopg.rows import dict_row
from sqlalchemy import text

from app.orders.lifecycle import ReconciledPayment, mark_paid
from app.orders.lifecycle import enabled as orders_enabled
from app.shopify.mirror import pages
from app.shopify.mutations import gid
from app.shopify.topics import order_reference

ORDER_LIST = """query ReconcilePaidOrders($after: String, $filter: String!) {
  orders(first: 100, after: $after, query: $filter, sortKey: UPDATED_AT) {
    nodes { id tags }
    pageInfo { hasNextPage endCursor }
  }
}"""

DRAFT_PAYMENT = """query ReconcileDraftPayment($id: ID!) {
  draftOrder(id: $id) {
    id
    order {
      id displayFinancialStatus cancelledAt
      currentTotalPriceSet { presentmentMoney { amount currencyCode } }
      totalReceivedSet { presentmentMoney { amount currencyCode } }
      totalRefundedSet { presentmentMoney { amount currencyCode } }
    }
  }
}"""

CONFLICT_TYPE = "local_order_payment_conflict"


def enabled():
    return (
        orders_enabled()
        and os.environ.get("ORFATE_SHOPIFY_ORDER_RECONCILIATION_ENABLED") == "true"
    )


def draft_payment(client, draft_id, resource):
    try:
        gid(draft_id, "DraftOrder")
    except ValueError:
        return None
    draft = client.execute(DRAFT_PAYMENT, {"id": draft_id})["draftOrder"]
    if not draft or draft["id"] != draft_id:
        return None
    order = draft["order"]
    if (
        not order
        or order["id"] != resource
        or order["displayFinancialStatus"] != "PAID"
        or order["cancelledAt"] is not None
    ):
        return None

    def minor(field):
        data = order[field]["presentmentMoney"]
        if data["currencyCode"] != "USD":
            raise ValueError
        amount = Decimal(data["amount"])
        if not amount.is_finite() or not 0 <= amount <= 10**9:
            raise ValueError
        cents = int(amount * 100)
        if amount != Decimal(cents).scaleb(-2):
            raise ValueError
        return cents

    try:
        total = minor("currentTotalPriceSet")
        if total != minor("totalReceivedSet") or minor("totalRefundedSet") != 0:
            return None
    except (InvalidOperation, KeyError, TypeError, ValueError):
        return None
    return ReconciledPayment(draft_id, total)


def review_payment(connection, reference):
    message = f"Order {reference} needs payment reconciliation review."
    connection.execute(
        text("""
        INSERT INTO alerts(type,severity,content,status)
        SELECT :type,'important',:message,'open'
        WHERE NOT EXISTS (
            SELECT 1 FROM alerts
            WHERE type=:type AND content=:message AND status='open' AND deleted_at IS NULL
        )
        """),
        {"type": CONFLICT_TYPE, "message": message},
    )


def recover_paid_orders(engine, client, filter_value):
    recovered = 0
    for order in pages(
        client,
        ORDER_LIST,
        {"filter": f"{filter_value} financial_status:paid"},
        "orders",
    ):
        reference = order_reference(order["tags"])
        if not reference:
            continue
        resource = gid(order["id"], "Order")
        with engine.connect() as connection:
            local = (
                connection.execute(
                    text("""
                SELECT shopify_draft_order_id,shopify_order_id,status
                FROM orders
                WHERE order_no=:reference AND local_checkout AND type='normal' AND deleted_at IS NULL
                """),
                    {"reference": reference},
                )
                .mappings()
                .one_or_none()
            )
        if local is None or (
            local["shopify_order_id"] == resource
            and local["status"] != "pending_payment"
        ):
            continue
        payment = (
            draft_payment(client, local["shopify_draft_order_id"], resource)
            if local["status"] == "pending_payment" and local["shopify_draft_order_id"]
            else None
        )
        with engine.begin() as connection:
            if payment is None:
                review_payment(connection, reference)
                continue
            with connection.connection.driver_connection.cursor(
                row_factory=dict_row
            ) as cursor:
                result = mark_paid(
                    cursor,
                    reference,
                    resource,
                    datetime.now(UTC),
                    reconciliation=payment,
                )
            if result == "conflict":
                review_payment(connection, reference)
            elif result == "processed":
                recovered += 1
    return recovered
