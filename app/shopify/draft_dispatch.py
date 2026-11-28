"""Persist checkout draft dispatches before making a non-idempotent Shopify call."""

from datetime import UTC, datetime
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from psycopg.rows import dict_row
from sqlalchemy import text

from app.core.emergency import lock_emergency
from app.orders.lifecycle import record_cancellation
from app.shopify.client import SHOP, ShopifyError
from app.shopify.draft_orders import TOTAL_FIELDS, DraftCalculationError
from app.shopify.outbox import advisory, alert
from app.shopify.topics import order_reference

TABLE = "shopify_checkout_drafts"
MAX_RECOVERIES = 6
CLOSE_LOOKUP_DELAY = 120
ORDER_FIELDS = """
    o.order_no, o.group_no, o.payment_due_at, o.draft_close_reason, o.currency, o.subtotal_minor, o.shipping_minor,
    o.discount_minor, o.tax_minor, o.total_minor,
    (o.local_checkout AND o.type='normal' AND o.status='pending_payment'
     AND o.deleted_at IS NULL AND o.payment_due_at > clock_timestamp()
     AND o.draft_close_reason IS NULL
     AND o.shopify_draft_order_id IS NULL AND o.shopify_order_id IS NULL
     AND o.payment_url_enc IS NULL) AS payable
"""


def totals(row):
    return {key: row[key] for key in (*TOTAL_FIELDS, "currency")}


def bound_to_order(payload, order):
    tags = payload.get("tags")
    return (
        order_reference(tags) == order["order_no"]
        and order["order_no"] in tags
        and order["group_no"] in tags
        and datetime.fromisoformat(payload["reserveInventoryUntil"])
        == order["payment_due_at"]
    )


def enqueue(db, crypto, order_id, payload, *, shop):
    """Enqueue once in the same transaction as the pending order and reservation."""
    if not SHOP.fullmatch(shop):
        raise ValueError("Invalid Shopify shop")
    order = db.execute(
        f"SELECT {ORDER_FIELDS} FROM orders o WHERE o.id=%s FOR UPDATE", (order_id,)
    ).fetchone()
    if not order or not bound_to_order(payload, order):
        raise ValueError("Shopify draft request must match the checkout order")
    existing = db.execute(
        "SELECT shop FROM shopify_checkout_drafts WHERE order_id=%s", (order_id,)
    ).fetchone()
    if existing:
        if existing["shop"] != shop:
            raise ValueError("Shopify draft dispatch already belongs to a shop")
        return False
    if (
        not order["payable"]
        or order["currency"] != "USD"
        or payload.get("presentmentCurrencyCode") != "USD"
    ):
        raise ValueError("Shopify draft requires a new USD pending order")
    encrypted = crypto.encrypt(
        "checkout",
        TABLE,
        "request_enc",
        order["order_no"],
        {"input": payload, "totals": totals(order), "shop": shop},
    )
    db.execute(
        "INSERT INTO shopify_checkout_drafts(order_id,shop,request_enc) VALUES (%s,%s,%s)",
        (order_id, shop, encrypted),
    )
    return True


def claim(engine, shop):
    with engine.begin() as connection:
        job = (
            connection.execute(
                text("""
            SELECT d.order_id,d.state FROM shopify_checkout_drafts d JOIN orders o ON o.id=d.order_id
            WHERE d.shop=:shop AND d.state IN ('queued','sending') AND d.not_before<=clock_timestamp()
                AND o.draft_close_reason IS NULL
            ORDER BY d.not_before,d.order_id LIMIT 1 FOR UPDATE OF d SKIP LOCKED
        """),
                {"shop": shop},
            )
            .mappings()
            .one_or_none()
        )
        if job is None:
            return None
        token = uuid4()
        # A committed sending record is required before any create. A stalled claim
        # is recovered by querying for the order tag, even if it stalled before I/O.
        connection.execute(
            text("""
            UPDATE shopify_checkout_drafts SET state='sending',claim_token=:token,
                claimed_at=COALESCE(claimed_at,clock_timestamp()),
                not_before=clock_timestamp()+interval '2 minutes',
                recoveries=recoveries+CASE WHEN state='sending' THEN 1 ELSE 0 END
            WHERE order_id=:id
        """),
            {"token": token, "id": job["order_id"]},
        )
        return job["order_id"], token, job["state"] == "queued"


def _set_state(connection, job, state, *, error=None, draft_id=None, delay=0):
    connection.execute(
        text("""
        UPDATE shopify_checkout_drafts SET state=:state,last_error=:error,draft_id=:draft_id,
            request_enc=CASE WHEN :state IN ('queued','sending') THEN request_enc END,
            claimed_at=CASE WHEN :state<>'queued' THEN claimed_at END, claim_token=NULL,
            not_before=clock_timestamp()+make_interval(secs=>:delay)
        WHERE order_id=:id
    """),
        {
            "id": job["order_id"],
            "state": state,
            "error": error,
            "draft_id": draft_id,
            "delay": delay,
        },
    )


def _review(connection, job, code, *, draft_id=None):
    _set_state(connection, job, "review", error=code, draft_id=draft_id)
    alert(
        connection,
        "shopify_draft_dispatch_review",
        f"Draft for {job['order_no']} requires review ({code}).",
    )


def _publish(connection, crypto, job, draft):
    reference = job["order_no"]
    encrypted = crypto.encrypt(
        "checkout", "orders", "payment_url_enc", reference, draft.invoice_url
    )
    advisory(connection, f"shopify-draft:{draft.id}")
    updated = connection.execute(
        text("""
        UPDATE orders o SET shopify_draft_order_id=:draft,payment_url_enc=:link,
            updated_at=clock_timestamp(),version=version+1
        WHERE o.id=:id AND o.order_no=:reference AND o.group_no=:group_no
            AND o.local_checkout AND o.type='normal'
            AND o.status='pending_payment' AND o.deleted_at IS NULL
            AND o.draft_close_reason IS NULL
            AND o.payment_due_at=:due AND :reserved>clock_timestamp()
            AND o.shopify_draft_order_id IS NULL AND o.shopify_order_id IS NULL
            AND o.payment_url_enc IS NULL
            AND (o.currency,o.subtotal_minor,o.shipping_minor,o.discount_minor,o.tax_minor,o.total_minor)=
                (:currency,:subtotal_minor,:shipping_minor,:discount_minor,:tax_minor,:total_minor)
            AND NOT EXISTS (SELECT 1 FROM orders other WHERE other.shopify_draft_order_id=:draft)
    """),
        totals(job)
        | {
            "id": job["order_id"],
            "reference": reference,
            "group_no": job["group_no"],
            "due": job["payment_due_at"],
            "reserved": draft.reserved_until,
            "draft": draft.id,
            "link": encrypted,
        },
    )
    if updated.rowcount:
        _set_state(connection, job, "ready", draft_id=draft.id)
    else:
        _review(connection, job, "shopify_draft_order_changed", draft_id=draft.id)


def _recover(connection, adapter, crypto, job, request):
    if job["recoveries"] > MAX_RECOVERIES:
        _review(
            connection,
            job,
            "shopify_draft_recovery_exhausted",
            draft_id=job["draft_id"],
        )
        return
    draft_id = job["draft_id"]
    try:
        if draft_id is None:
            draft_id = adapter.find_id(job["order_no"], attempts=1)
        if draft_id is None:
            raise ShopifyError("shopify_draft_not_indexed", retryable=True)
        if (
            not job["payable"]
            or totals(job) != request["totals"]
            or not bound_to_order(request["input"], job)
        ):
            _review(connection, job, "shopify_draft_order_changed", draft_id=draft_id)
            return
        draft = adapter.read_for_checkout(
            draft_id, request["input"], request["totals"], attempts=1
        )
    except ShopifyError as error:
        if error.retryable and job["recoveries"] < MAX_RECOVERIES:
            _set_state(
                connection,
                job,
                "sending",
                error=error.code,
                draft_id=draft_id,
                delay=max(error.delay, 30 * 2 ** (job["recoveries"] - 1)),
            )
        else:
            _review(connection, job, error.code, draft_id=draft_id)
        return
    _publish(connection, crypto, job, draft)


def _send(connection, adapter, crypto, job, request):
    if (
        not job["payable"]
        or totals(job) != request["totals"]
        or not bound_to_order(request["input"], job)
    ):
        _review(connection, job, "shopify_draft_order_changed")
        return
    try:
        draft = adapter.create_once(request["input"], request["totals"])
    except ShopifyError as error:
        if error.code == "shopify_budget" or (
            isinstance(error, DraftCalculationError) and error.retryable
        ):
            _set_state(
                connection, job, "queued", error=error.code, delay=max(30, error.delay)
            )
        elif (
            isinstance(error, DraftCalculationError)
            or error.code == "shopify_draft_rejected"
        ):
            _review(connection, job, error.code)
        else:
            _set_state(connection, job, "sending", error=error.code, delay=30)
        return
    _publish(connection, crypto, job, draft)


def process_one(engine, adapter, crypto, *, shop):
    if adapter.client.origin != f"https://{shop}":
        raise ValueError("Draft Worker and Shopify client must use the same shop")
    claimed = claim(engine, shop)
    if claimed is None:
        return False
    order_id, token, send = claimed
    with engine.begin() as connection:
        if send:
            lock_emergency(connection)
        job = (
            connection.execute(
                text(f"""
            SELECT d.order_id,d.request_enc,d.recoveries,d.draft_id,{ORDER_FIELDS}
            FROM shopify_checkout_drafts d JOIN orders o ON o.id=d.order_id
            WHERE d.order_id=:id AND d.claim_token=:token FOR UPDATE OF d
        """),
                {"id": order_id, "token": token},
            )
            .mappings()
            .one_or_none()
        )
        if job is None:
            return True
        if send and (
            job["draft_close_reason"]
            or connection.scalar(
                text("SELECT value FROM settings WHERE setting_key='emergency_stop'")
            )
        ):
            _set_state(connection, job, "queued", delay=30)
            return True
        try:
            request = crypto.decrypt(
                "checkout", TABLE, "request_enc", job["order_no"], job["request_enc"]
            )
            if request["shop"] != shop:
                raise ValueError("Shopify draft request no longer matches the order")
        except (InvalidTag, KeyError, TypeError, ValueError):
            _review(
                connection, job, "shopify_draft_input_invalid", draft_id=job["draft_id"]
            )
            return True
        if send:
            _send(connection, adapter, crypto, job, request)
        else:
            _recover(connection, adapter, crypto, job, request)
    return True


def process_close_one(engine, adapter, *, shop):
    if adapter.client.origin != f"https://{shop}":
        raise ValueError("Draft Worker and Shopify client must use the same shop")
    with engine.begin() as connection:
        lock_emergency(connection)
        if connection.scalar(
            text("SELECT value FROM settings WHERE setting_key='emergency_stop'")
        ):
            return False
        job = (
            connection.execute(
                text("""
            SELECT d.order_id,d.state,d.draft_id,d.close_attempts,o.order_no,o.draft_close_reason
            FROM shopify_checkout_drafts d JOIN orders o ON o.id=d.order_id
            WHERE d.shop=:shop AND d.state IN ('queued','sending','ready','review','delete_confirmed','close_check')
              AND d.not_before<=clock_timestamp() AND o.draft_close_reason IS NOT NULL
              AND o.status='pending_payment' AND o.deleted_at IS NULL
            ORDER BY d.not_before,d.order_id LIMIT 1 FOR UPDATE OF d SKIP LOCKED
        """),
                {"shop": shop},
            )
            .mappings()
            .one_or_none()
        )
        if job is None:
            return False
        draft_id = job["draft_id"]
        try:
            if job["state"] in ("delete_confirmed", "close_check"):
                if adapter.order_exists(job["order_no"]):
                    raise ShopifyError("shopify_draft_linked_order_found")
                if job["state"] == "delete_confirmed":
                    _set_state(
                        connection,
                        job,
                        "close_check",
                        draft_id=draft_id,
                        delay=CLOSE_LOOKUP_DELAY,
                    )
                    return True
            elif job["state"] != "queued":
                if draft_id is None:
                    draft_id = adapter.find_id(job["order_no"], attempts=1)
                if draft_id is None:
                    raise ShopifyError(
                        "shopify_draft_close_not_indexed", retryable=True
                    )
                if not adapter.delete_unpaid(draft_id, job["order_no"], attempts=1):
                    raise ShopifyError("shopify_draft_close_missing")
                # Shopify can delete a draft that became a real order since our pre-read.
                _set_state(
                    connection,
                    job,
                    "delete_confirmed",
                    draft_id=draft_id,
                    delay=CLOSE_LOOKUP_DELAY,
                )
                return True
        except ShopifyError as error:
            _finish_close_failure(connection, job, draft_id, error)
            return True
        with connection.connection.driver_connection.cursor(row_factory=dict_row) as db:
            order = db.execute(
                """
                SELECT id FROM orders WHERE id=%s AND status='pending_payment' AND deleted_at IS NULL
                    AND draft_close_reason=%s FOR UPDATE
            """,
                (job["order_id"], job["draft_close_reason"]),
            ).fetchone()
            if order is None:
                _finish_close_failure(
                    connection,
                    job,
                    draft_id,
                    ShopifyError("shopify_draft_order_changed"),
                )
                return True
            record_cancellation(
                db, order, datetime.now(UTC), reason=job["draft_close_reason"]
            )
        _set_state(connection, job, "closed", draft_id=draft_id)
        return True


def _finish_close_failure(connection, job, draft_id, error):
    count = job["close_attempts"] + 1
    connection.execute(
        text(
            "UPDATE shopify_checkout_drafts SET close_attempts=:count WHERE order_id=:id"
        ),
        {"id": job["order_id"], "count": count},
    )
    if count < MAX_RECOVERIES and (
        error.retryable or error.code == "shopify_draft_delete_unconfirmed"
    ):
        _set_state(
            connection,
            job,
            job["state"],
            error=error.code,
            draft_id=draft_id,
            delay=max(error.delay, 30 * 2 ** (count - 1)),
        )
        return
    _set_state(connection, job, "close_review", error=error.code, draft_id=draft_id)
    alert(
        connection,
        "shopify_draft_close_review",
        f"Draft closure for {job['order_no']} requires review ({error.code}).",
    )
