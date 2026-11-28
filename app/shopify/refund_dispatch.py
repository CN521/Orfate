"""Send approved Shopify refund intents and settle them from verified transactions."""

import json
from uuid import uuid4

from sqlalchemy import text

from app.core.emergency import lock_emergency
from app.shopify.client import SHOP, ShopifyError
from app.shopify.mutations import gid, identifier
from app.shopify.outbox import advisory, alert

MAX_WRITE_ATTEMPTS = 6
POLL_SECONDS = 120


def enqueue(connection, order_id, operation_key, amount_minor, *, shop, line_id=None):
    """Store a business-approved refund in the caller's transaction."""
    identifier(operation_key)
    if not SHOP.fullmatch(shop) or type(amount_minor) is not int or amount_minor <= 0:
        raise ValueError("Invalid authorized refund")
    if line_id is not None:
        gid(line_id, "LineItem")
    order = (
        connection.execute(
            text("""
        SELECT o.shopify_order_id,o.currency,o.paid_at,o.total_minor,o.refund_minor,d.shop
        FROM orders o JOIN shopify_checkout_drafts d ON d.order_id=o.id
        WHERE o.id=:id AND o.local_checkout AND o.type='normal' AND o.deleted_at IS NULL
        FOR UPDATE OF o
    """),
            {"id": order_id},
        )
        .mappings()
        .one_or_none()
    )
    if (
        not order
        or order["shop"] != shop
        or order["currency"] != "USD"
        or not order["paid_at"]
    ):
        raise ValueError("Refund requires a paid Shopify checkout in this shop")
    remote_order = gid(order["shopify_order_id"], "Order")
    existing = (
        connection.execute(
            text("""
        SELECT id,amount_minor,line_id,shop,remote_order_id FROM shopify_refund_requests
        WHERE order_id=:order_id AND operation_key=:key
    """),
            {"order_id": order_id, "key": operation_key},
        )
        .mappings()
        .one_or_none()
    )
    if existing:
        if (
            existing["amount_minor"],
            existing["line_id"],
            existing["shop"],
            existing["remote_order_id"],
        ) != (amount_minor, line_id, shop, remote_order):
            raise ValueError("Refund operation already has different terms")
        return existing["id"]
    if amount_minor > order["total_minor"] - order["refund_minor"]:
        raise ValueError("Refund exceeds the remaining amount")
    request = uuid4()
    created = connection.execute(
        text("""
        INSERT INTO shopify_refund_requests(id,order_id,operation_key,shop,remote_order_id,
            amount_minor,paid_minor,refunded_before_minor,line_id)
        VALUES (:id,:order_id,:key,:shop,:remote_order,:amount,:paid,:refunded,:line)
        ON CONFLICT (order_id) WHERE state<>'succeeded' DO NOTHING
    """),
        {
            "id": request,
            "order_id": order_id,
            "key": operation_key,
            "shop": shop,
            "remote_order": remote_order,
            "amount": amount_minor,
            "paid": order["total_minor"],
            "refunded": order["refund_minor"],
            "line": line_id,
        },
    )
    if created.rowcount != 1:
        raise ValueError("Another refund for this order needs resolution")
    return request


def _state(
    connection, job, state, *, remote_id=None, error=None, delay=0, attempt=False
):
    connection.execute(
        text("""
        UPDATE shopify_refund_requests SET state=:state,remote_refund_id=COALESCE(:remote,remote_refund_id),
            last_error=:error,not_before=clock_timestamp()+make_interval(secs=>:delay),
            attempts=attempts+:attempt WHERE id=:id
    """),
        {
            "id": job["id"],
            "state": state,
            "remote": remote_id,
            "error": error,
            "delay": delay,
            "attempt": int(attempt),
        },
    )


def _review(connection, job, code, *, remote_id=None):
    _state(connection, job, "review", remote_id=remote_id, error=code)
    alert(
        connection,
        "shopify_refund_review",
        f"Refund {job['id']} for {job['order_no']} requires review ({code}).",
    )


def _still_matches(job):
    return (
        job["local_order"] == job["remote_order_id"]
        and job["local_shop"] == job["shop"]
        and job["valid_order"]
        and job["local_paid"] == job["paid_minor"]
        and job["local_refunded"] == job["refunded_before_minor"]
    )


def _prepare(adapter, job):
    return adapter.prepare(
        job["remote_order_id"],
        job["order_no"],
        job["id"],
        amount=job["amount_minor"],
        paid=job["paid_minor"],
        refunded=job["refunded_before_minor"],
        line_id=job["line_id"],
    )


def _observe(connection, job, observation):
    advisory(connection, f"shopify-refund:{job['shop']}:{observation.id}")
    if connection.scalar(
        text("""
        SELECT 1 FROM shopify_refund_requests WHERE shop=:shop AND remote_refund_id=:refund AND id<>:id
    """),
        {"shop": job["shop"], "refund": observation.id, "id": job["id"]},
    ):
        _review(connection, job, "shopify_refund_already_linked")
        return
    if observation.status == "pending":
        _state(connection, job, "pending", remote_id=observation.id, delay=POLL_SECONDS)
        return
    settled = connection.execute(
        text("""
        UPDATE orders SET refund_minor=refund_minor+:amount,refund_reference=:refund,
            refund_at=clock_timestamp(),updated_at=clock_timestamp(),version=version+1
        WHERE id=:id AND local_checkout AND type='normal' AND deleted_at IS NULL AND paid_at IS NOT NULL
            AND shopify_order_id=:remote_order AND currency='USD'
            AND total_minor=:paid AND refund_minor=:refunded
            AND EXISTS (SELECT 1 FROM shopify_checkout_drafts WHERE order_id=:id AND shop=:shop)
    """),
        {
            "id": job["order_id"],
            "shop": job["shop"],
            "remote_order": job["remote_order_id"],
            "amount": job["amount_minor"],
            "paid": job["paid_minor"],
            "refunded": job["refunded_before_minor"],
            "refund": observation.id,
        },
    )
    if settled.rowcount == 1:
        _state(connection, job, "succeeded", remote_id=observation.id)
    else:
        _review(
            connection, job, "shopify_refund_order_changed", remote_id=observation.id
        )


def _run(connection, adapter, job):
    if job["state"] == "queued":
        if not _still_matches(job):
            _review(connection, job, "shopify_refund_order_changed")
            return
        plan = _prepare(adapter, job)
        # Commit the complete mutation body before dispatch. The clock starts here,
        # conservatively before Shopify could first receive the idempotency key.
        connection.execute(
            text("""
            UPDATE shopify_refund_requests SET state='sending',plan=CAST(:plan AS jsonb),
                started_at=clock_timestamp(),last_error=NULL,attempts=0 WHERE id=:id
        """),
            {"id": job["id"], "plan": json.dumps(plan)},
        )
        return

    plan, key = job["plan"], job["id"]
    observed = adapter.reconcile(
        plan, job["order_no"], key, remote_id=job["remote_refund_id"]
    )
    if observed is not None:
        _observe(connection, job, observed)
        return
    if not job["can_send"] or job["attempts"] >= MAX_WRITE_ATTEMPTS:
        _review(connection, job, "shopify_refund_retry_window_closed")
        return
    if connection.scalar(
        text("SELECT value FROM settings WHERE setting_key='emergency_stop'")
    ):
        _state(connection, job, "sending", delay=POLL_SECONDS)
        return
    if not _still_matches(job):
        _review(connection, job, "shopify_refund_order_changed")
        return
    try:
        current = _prepare(adapter, job)
    except ShopifyError as error:
        if error.code in {
            "shopify_refund_reference_exists",
            "shopify_refund_balance_mismatch",
        }:
            # A previous submission can affect the order before its refund is visible.
            raise ShopifyError("shopify_refund_not_visible", retryable=True) from error
        raise
    if current != plan:
        _review(connection, job, "shopify_refund_plan_changed")
        return
    _observe(connection, job, adapter.submit(plan, key))


def process_one(engine, adapter, *, shop):
    if adapter.client.origin != f"https://{shop}":
        raise ValueError("Refund Worker and Shopify client must use the same shop")
    with engine.begin() as connection:
        lock_emergency(connection)
        job = (
            connection.execute(
                text("""
            SELECT r.*,o.order_no,o.shopify_order_id AS local_order,d.shop AS local_shop,
                o.total_minor AS local_paid,o.refund_minor AS local_refunded,
                (o.paid_at IS NOT NULL AND o.local_checkout AND o.type='normal'
                 AND o.deleted_at IS NULL AND o.currency='USD') AS valid_order,
                r.started_at>clock_timestamp()-interval '23 hours' AS can_send
            FROM shopify_refund_requests r JOIN orders o ON o.id=r.order_id
            LEFT JOIN shopify_checkout_drafts d ON d.order_id=o.id
            WHERE r.shop=:shop AND r.state IN ('queued','sending','pending') AND r.not_before<=clock_timestamp()
            ORDER BY r.not_before,r.id LIMIT 1 FOR UPDATE OF r SKIP LOCKED
        """),
                {"shop": shop},
            )
            .mappings()
            .one_or_none()
        )
        if job is None:
            return False
        try:
            _run(connection, adapter, job)
        except ShopifyError as error:
            if error.retryable and (
                job["state"] == "pending" or job["attempts"] < MAX_WRITE_ATTEMPTS
            ):
                _state(
                    connection,
                    job,
                    job["state"],
                    error=error.code,
                    delay=max(POLL_SECONDS, error.delay),
                    attempt=True,
                )
            else:
                _review(connection, job, error.code)
        return True
