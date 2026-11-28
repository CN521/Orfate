"""Send approved Shopify refund intents and settle them from verified transactions."""

import json
from datetime import UTC, datetime

from psycopg.rows import dict_row
from pydantic import ValidationError
from sqlalchemy import text

from app.core.emergency import lock_emergency
from app.core.errors import ApiError
from app.orders import refund_workflow
from app.shopify.client import ShopifyError
from app.shopify.outbox import advisory, alert

MAX_WRITE_ATTEMPTS = 6
POLL_SECONDS = 120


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
    if job["purpose"] == "aftersale":
        with connection.connection.driver_connection.cursor(row_factory=dict_row) as db:
            refund_workflow.review_aftersale(db, job["case_id"], datetime.now(UTC))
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
    if job["purpose"] == "cancel" and (
        not job["can_cancel"]
        or adapter.cancellation_state(
            job["remote_order_id"],
            job["order_no"],
            expected_refund=job["refunded_before_minor"],
        )
        != "open"
    ):
        raise ShopifyError("shopify_paid_order_not_cancellable")
    return adapter.prepare(
        job["remote_order_id"],
        job["order_no"],
        job["id"],
        amount=job["amount_minor"],
        paid=job["paid_minor"],
        refunded=job["refunded_before_minor"],
        line_id=job["line_id"],
        unit_no=job["unit_no"],
        variant_gid=job["variant_gid"],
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
    if settled.rowcount != 1:
        _review(
            connection, job, "shopify_refund_order_changed", remote_id=observation.id
        )
        return
    if job["purpose"] == "cancel":
        _state(connection, job, "closing", remote_id=observation.id)
        return
    if job["purpose"] == "aftersale":
        try:
            with (
                connection.begin_nested(),
                connection.connection.driver_connection.cursor(
                    row_factory=dict_row
                ) as db,
            ):
                refund_workflow.finish_aftersale(
                    db, job, observation.id, datetime.now(UTC)
                )
        except (ApiError, ValidationError):
            _review(
                connection,
                job,
                "shopify_refund_disposition_review",
                remote_id=observation.id,
            )
            return
    _state(connection, job, "succeeded", remote_id=observation.id)


def _finish_cancellation(connection, job):
    try:
        with (
            connection.begin_nested(),
            connection.connection.driver_connection.cursor(row_factory=dict_row) as db,
        ):
            refund_workflow.finish_cancel(db, job, datetime.now(UTC))
    except ApiError:
        _review(connection, job, "shopify_paid_cancel_disposition_review")
        return
    _state(connection, job, "closed")


def _stopped(connection):
    return connection.scalar(
        text("SELECT value FROM settings WHERE setting_key='emergency_stop'")
    )


def _close_order(connection, adapter, job):
    if (
        not job["can_cancel"]
        or job["local_refunded"] != job["refunded_before_minor"] + job["amount_minor"]
    ):
        _review(connection, job, "shopify_paid_order_not_cancellable")
        return False
    remote = _remote_cancellation(adapter, job)
    if remote == "closed":
        _finish_cancellation(connection, job)
    elif remote == "blocked" or (
        job["state"] == "close_wait" and job["attempts"] >= MAX_WRITE_ATTEMPTS
    ):
        _review(connection, job, "shopify_order_cancellation_unconfirmed")
    elif job["state"] == "closing" and not _stopped(connection):
        # Commit before sending the one cancellation mutation. Recovery only reads.
        connection.execute(
            text("""
            UPDATE shopify_refund_requests SET state='close_wait',attempts=0,
                not_before=clock_timestamp()+make_interval(secs=>:delay) WHERE id=:id
        """),
            {"id": job["id"], "delay": POLL_SECONDS},
        )
        return True
    else:
        _state(
            connection,
            job,
            job["state"],
            delay=POLL_SECONDS,
            attempt=job["state"] == "close_wait",
        )
    return False


def _remote_cancellation(adapter, job):
    return adapter.cancellation_state(
        job["remote_order_id"],
        job["order_no"],
        expected_refund=job["refunded_before_minor"] + job["amount_minor"],
    )


def _run(connection, adapter, job):
    if job["state"] in {"closing", "close_wait"}:
        return _close_order(connection, adapter, job)
    if job["state"] == "queued":
        if not _still_matches(job):
            _review(connection, job, "shopify_refund_order_changed")
            return
        if job["purpose"] == "cancel" and job["amount_minor"] == 0:
            _state(connection, job, "closing")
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
    if _stopped(connection):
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


def _send_cancellation(engine, adapter, job):
    with engine.begin() as connection:
        lock_emergency(connection)
        active = connection.scalar(
            text("""
            SELECT 1 FROM shopify_refund_requests WHERE id=:id AND state='close_wait' AND attempts=0 FOR UPDATE
        """),
            {"id": job["id"]},
        )
        if not active:
            return
        if _stopped(connection):
            _state(connection, job, "closing", delay=POLL_SECONDS)
            return
        try:
            state = _remote_cancellation(adapter, job)
            if state == "closed":
                _finish_cancellation(connection, job)
            elif state == "open":
                adapter.cancel_without_refund(job["remote_order_id"])
            else:
                _review(connection, job, "shopify_paid_order_not_cancellable")
        except ShopifyError as error:
            _state(connection, job, "close_wait", error=error.code, delay=POLL_SECONDS)


def process_one(engine, adapter, *, shop):
    if adapter.client.origin != f"https://{shop}":
        raise ValueError("Refund Worker and Shopify client must use the same shop")
    send_cancel = False
    with engine.begin() as connection:
        lock_emergency(connection)
        job = (
            connection.execute(
                text("""
            SELECT r.*,o.order_no,o.shopify_order_id AS local_order,d.shop AS local_shop,
                o.total_minor AS local_paid,o.refund_minor AS local_refunded,
                (o.paid_at IS NOT NULL AND o.local_checkout AND o.type='normal'
                 AND o.deleted_at IS NULL AND o.currency='USD') AS valid_order,
                (o.status='paid' AND o.paid_cancel_pending AND o.deleted_at IS NULL
                 AND o.shopify_order_id=r.remote_order_id AND d.shop=r.shop
                 AND NOT EXISTS (SELECT 1 FROM shipments WHERE order_id=o.id AND shipped_at IS NOT NULL AND deleted_at IS NULL)) AS can_cancel,
                r.started_at>clock_timestamp()-interval '23 hours' AS can_send
            FROM shopify_refund_requests r JOIN orders o ON o.id=r.order_id
            LEFT JOIN shopify_checkout_drafts d ON d.order_id=o.id
            WHERE r.shop=:shop AND r.state IN ('queued','sending','pending','closing','close_wait') AND r.not_before<=clock_timestamp()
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
            send_cancel = _run(connection, adapter, job)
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
    if send_cancel:
        _send_cancellation(engine, adapter, job)
    return True
