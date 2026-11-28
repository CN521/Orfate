"""Dispatch each packed shipment once and reconcile its Shopify receipt."""

import json
from datetime import UTC, datetime

from psycopg.rows import dict_row
from sqlalchemy import text

from app.core.emergency import lock_emergency
from app.core.errors import ApiError
from app.orders import packing
from app.orders.delivery import carrier_update
from app.orders.lifecycle import managed_order
from app.shopify.client import ShopifyError
from app.shopify.outbox import advisory, alert

MAX_ATTEMPTS = 6
POLL_SECONDS = 60


def _state(
    connection, job, state, *, remote=None, error=None, delay=0, increment=False
):
    connection.execute(
        text("""
        UPDATE shopify_fulfillment_dispatches SET state=:state,remote_id=COALESCE(:remote,remote_id),last_error=:error,
            not_before=clock_timestamp()+make_interval(secs=>:delay),attempts=attempts+:increment
        WHERE shipment_id=:id
    """),
        {
            "id": job["shipment_id"],
            "state": state,
            "remote": remote,
            "error": error,
            "delay": delay,
            "increment": int(increment),
        },
    )


def _review(connection, job, code):
    _state(connection, job, "review", error=code)
    alert(
        connection,
        "shopify_fulfillment_review",
        f"Shipment for {job['order_no']} requires review ({code}).",
    )


def _stopped(connection):
    return connection.scalar(
        text("SELECT value FROM settings WHERE setting_key='emergency_stop'")
    )


def _other_dispatch_has(connection, job, remote):
    return connection.scalar(
        text("""
        SELECT 1 FROM shopify_fulfillment_dispatches WHERE remote_id=:id AND shipment_id<>:shipment
    """),
        {"id": remote, "shipment": job["shipment_id"]},
    )


def _verified_selection(db, job):
    order = packing.order(db, job["order_no"], lock=True)
    staged = packing.shipment(db, order["id"])
    managed = managed_order(db, order["id"])
    if (
        order["status"] != "paid"
        or order["paid_cancel_pending"]
        or order["shopify_order_id"] != job["order_gid"]
        or not managed
        or managed["shop"] != job["shop"]
        or not staged
        or staged["id"] != job["shipment_id"]
        or staged["shipped_at"]
    ):
        raise ApiError("packing_order_unavailable")
    units, photos = packing.dispatch_selection(db, order, staged)
    if units != job["request"]["items"] or not set(job["request"]["photos"]).issubset(
        photos
    ):
        raise ApiError("packing_incomplete")
    return order, staged, units


def _finish(connection, job, receipt):
    advisory(connection, f"shopify-fulfillment:{receipt.id}")
    if _other_dispatch_has(connection, job, receipt.id) or connection.scalar(
        text("""
        SELECT 1 FROM shipments WHERE shopify_fulfillment_id=:id AND id<>:shipment
    """),
        {"id": receipt.id, "shipment": job["shipment_id"]},
    ):
        _review(connection, job, "shopify_fulfillment_already_linked")
        return
    driver = connection.connection.driver_connection
    request = job["request"]
    try:
        with connection.begin_nested(), driver.cursor(row_factory=dict_row) as db:
            order, staged, units = _verified_selection(db, job)
            for unit in units:
                line = job["plan"]["mapped"][str(unit["id"])]
                stored = db.execute(
                    """
                    UPDATE order_items SET shopify_line_id=%s WHERE id=%s AND (shopify_line_id IS NULL OR shopify_line_id=%s)
                """,
                    (line, unit["id"], line),
                )
                if stored.rowcount != 1:
                    raise ApiError("packing_incomplete")
            now = datetime.now(UTC)
            deadline = packing.evidence_deadline(now, request["evidence"])
            packing.finish_dispatch(
                driver,
                order,
                staged,
                units,
                request["photos"],
                job["staff_id"],
                request["carrier"],
                request["tracking"],
                request["evidence"],
                deadline,
                receipt.id,
                now,
            )
    except ApiError:
        _review(connection, job, "shopify_fulfillment_local_order_changed")
        return
    _state(connection, job, "confirmed", remote=receipt.id)
    if receipt.delivery_status:
        carrier_update(connection, receipt.id, receipt.delivery_status)


def _prepare(connection, adapter, job):
    if not job["eligible"]:
        _review(connection, job, "shopify_fulfillment_local_order_changed")
        return False
    if _stopped(connection):
        _state(connection, job, "queued", delay=POLL_SECONDS)
        return False
    plan = adapter.plan(
        job["order_gid"], job["order_no"], job["location_gid"], job["request"]
    )
    connection.execute(
        text("""
        UPDATE shopify_fulfillment_dispatches SET state='sending',plan=CAST(:plan AS jsonb),
            started_at=clock_timestamp(),attempts=0,last_error=NULL,
            not_before=clock_timestamp()+make_interval(secs=>:delay) WHERE shipment_id=:id
    """),
        {"id": job["shipment_id"], "plan": json.dumps(plan), "delay": 2 * POLL_SECONDS},
    )
    return True


def _send(engine, adapter, job):
    with engine.begin() as connection:
        lock_emergency(connection)
        plan = connection.scalar(
            text("""
            SELECT plan FROM shopify_fulfillment_dispatches
            WHERE shipment_id=:id AND state='sending' AND attempts=0 AND remote_id IS NULL FOR UPDATE
        """),
            {"id": job["shipment_id"]},
        )
        if plan is None:
            return
        if _stopped(connection):
            connection.execute(
                text("""
                UPDATE shopify_fulfillment_dispatches SET state='queued',plan=NULL,started_at=NULL,
                    not_before=clock_timestamp()+make_interval(secs=>:delay) WHERE shipment_id=:id
            """),
                {"id": job["shipment_id"], "delay": POLL_SECONDS},
            )
            return
        try:
            with connection.connection.driver_connection.cursor(
                row_factory=dict_row
            ) as db:
                _verified_selection(db, job)
            current = adapter.plan(
                job["order_gid"], job["order_no"], job["location_gid"], job["request"]
            )
        except ApiError:
            _review(connection, job, "shopify_fulfillment_local_order_changed")
            return
        except ShopifyError as error:
            _review(connection, job, error.code)
            return
        if current != plan:
            _review(connection, job, "shopify_fulfillment_plan_changed")
            return
        try:
            remote_id = adapter.submit(plan)
        except ShopifyError as error:
            # Shopify may have accepted the mutation despite the error. Poll without resending.
            _state(
                connection,
                job,
                "sending",
                error=error.code,
                delay=POLL_SECONDS,
                increment=True,
            )
        else:
            advisory(connection, f"shopify-fulfillment:{remote_id}")
            if _other_dispatch_has(connection, job, remote_id):
                _review(connection, job, "shopify_fulfillment_already_linked")
            else:
                _state(connection, job, "sending", remote=remote_id, increment=True)


def process_one(engine, adapter, *, shop):
    if adapter.client.origin != f"https://{shop}":
        raise ValueError("Fulfillment Worker and Shopify client must use the same shop")
    should_send = False
    with engine.begin() as connection:
        job = (
            connection.execute(
                text("""
            SELECT f.*, o.order_no,
              (o.status='paid' AND o.local_checkout AND o.type='normal' AND o.deleted_at IS NULL
               AND NOT o.paid_cancel_pending AND o.shopify_order_id=f.order_gid AND d.shop=f.shop
               AND s.local_packing AND s.shipped_at IS NULL AND s.deleted_at IS NULL) AS eligible
            FROM shopify_fulfillment_dispatches f JOIN orders o ON o.id=f.order_id
            JOIN shipments s ON s.id=f.shipment_id AND s.order_id=o.id
            LEFT JOIN shopify_checkout_drafts d ON d.order_id=o.id
            WHERE f.shop=:shop AND f.state IN ('queued','sending') AND f.not_before<=clock_timestamp()
            ORDER BY f.not_before,f.shipment_id LIMIT 1 FOR UPDATE OF f SKIP LOCKED
        """),
                {"shop": shop},
            )
            .mappings()
            .one_or_none()
        )
        if job is None:
            return False
        try:
            if job["state"] == "queued":
                should_send = _prepare(connection, adapter, job)
            else:
                receipt = adapter.recover(
                    job["order_gid"],
                    job["order_no"],
                    job["location_gid"],
                    job["plan"],
                    remote_id=job["remote_id"],
                )
                if receipt is None:
                    raise ShopifyError(
                        "shopify_fulfillment_not_visible", retryable=True
                    )
                _finish(connection, job, receipt)
        except ShopifyError as error:
            if error.retryable and job["attempts"] < MAX_ATTEMPTS:
                _state(
                    connection,
                    job,
                    job["state"],
                    error=error.code,
                    delay=max(POLL_SECONDS, error.delay),
                    increment=True,
                )
            else:
                _review(connection, job, error.code)
    if should_send:
        _send(engine, adapter, job)
    return True
