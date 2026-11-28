"""Persist an approved refund intent in its business transaction."""

import os
from uuid import uuid4

from psycopg.rows import dict_row

from app.shopify.client import SHOP
from app.shopify.mutations import gid, identifier


def enabled():
    return os.environ.get("ORFATE_SHOPIFY_REFUND_WORKER_ENABLED") == "true"


def record(db, order_id, operation_key):
    return db.execute(
        """
        SELECT id,amount_minor,line_id,shop,remote_order_id,state,purpose,case_id,staff_id,unit_no,variant_gid
        FROM shopify_refund_requests WHERE order_id=%s AND operation_key=%s
    """,
        (order_id, operation_key),
    ).fetchone()


def enqueue_intent(
    db,
    order_id,
    operation_key,
    amount_minor,
    *,
    shop,
    line_id=None,
    purpose="refund",
    case_id=None,
    staff_id=None,
    unit_no=None,
    variant_gid=None,
):
    identifier(operation_key)
    if (
        not SHOP.fullmatch(shop)
        or type(amount_minor) is not int
        or amount_minor < 0
        or (not amount_minor and purpose != "cancel")
    ):
        raise ValueError("Invalid authorized refund")
    if line_id is not None:
        gid(line_id, "LineItem")
    if variant_gid is not None:
        gid(variant_gid, "ProductVariant")
    order = db.execute(
        """
        SELECT o.shopify_order_id,o.currency,o.paid_at,o.total_minor,o.refund_minor,d.shop
        FROM orders o JOIN shopify_checkout_drafts d ON d.order_id=o.id
        WHERE o.id=%s AND o.local_checkout AND o.type='normal' AND o.deleted_at IS NULL
        FOR UPDATE OF o
    """,
        (order_id,),
    ).fetchone()
    if (
        not order
        or order["shop"] != shop
        or order["currency"] != "USD"
        or not order["paid_at"]
    ):
        raise ValueError("Refund requires a paid Shopify checkout in this shop")
    remote_order = gid(order["shopify_order_id"], "Order")
    existing = record(db, order_id, operation_key)
    if existing:
        original = tuple(
            existing[field]
            for field in (
                "amount_minor",
                "line_id",
                "shop",
                "remote_order_id",
                "purpose",
                "case_id",
                "staff_id",
                "unit_no",
                "variant_gid",
            )
        )
        if original != (
            amount_minor,
            line_id,
            shop,
            remote_order,
            purpose,
            case_id,
            staff_id,
            unit_no,
            variant_gid,
        ):
            raise ValueError("Refund operation already has different terms")
        return existing["id"]
    if amount_minor > order["total_minor"] - order["refund_minor"]:
        raise ValueError("Refund exceeds the remaining amount")
    if db.execute(
        "SELECT 1 FROM shopify_refund_requests WHERE order_id=%s AND state<>'succeeded'",
        (order_id,),
    ).fetchone():
        raise ValueError("Another refund for this order needs resolution")
    request = uuid4()
    created = db.execute(
        """
        INSERT INTO shopify_refund_requests(id,order_id,operation_key,shop,remote_order_id,
          amount_minor,paid_minor,refunded_before_minor,line_id,purpose,case_id,staff_id,unit_no,variant_gid)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (order_id) WHERE state<>'succeeded' DO NOTHING
    """,
        (
            request,
            order_id,
            operation_key,
            shop,
            remote_order,
            amount_minor,
            order["total_minor"],
            order["refund_minor"],
            line_id,
            purpose,
            case_id,
            staff_id,
            unit_no,
            variant_gid,
        ),
    )
    if created.rowcount != 1:
        raise ValueError("Another refund for this order needs resolution")
    return request


def enqueue(connection, *args, **kwargs):
    with connection.connection.driver_connection.cursor(row_factory=dict_row) as db:
        return enqueue_intent(db, *args, **kwargs)
