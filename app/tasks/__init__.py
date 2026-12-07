import logging
import os
from datetime import UTC, datetime

from celery import Celery
from celery.schedules import crontab
from celery.signals import after_setup_logger, after_setup_task_logger
from redis import Redis
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.admin.runtime import configured_service
from app.admin_system.approvals import ApprovalService
from app.admin_system.governance import approval_service
from app.algorithms.reference import verify_startup
from app.core.config import celery_broker_url
from app.core.errors import ApiError
from app.core.logging import protect_logging
from app.core.reading_crypto import configured_crypto
from app.orders.aftersales import enabled as local_aftersales_enabled
from app.orders.delivery import carrier_update, due_deliveries, fallback_days
from app.orders.holdings import enabled as local_holdings_enabled
from app.orders.lifecycle import enabled as local_orders_enabled
from app.orders.lifecycle import expire_pending, local_paid_event
from app.outreach import config as outreach_config
from app.outreach import current as current_demand
from app.outreach import reminders as element_email
from app.reading_ai import workflow as reading_ai
from app.shopify.client import MAX_ATTEMPTS, ShopifyError, configured_client
from app.shopify.draft_dispatch import process_close_one
from app.shopify.draft_dispatch import process_one as process_draft_dispatch
from app.shopify.draft_orders import ShopifyDraftTransport
from app.shopify.fulfillment_dispatch import process_one as process_fulfillment_dispatch
from app.shopify.fulfillment_intents import enabled as fulfillment_enabled
from app.shopify.fulfillment_remote import ShopifyFulfillmentTransport
from app.shopify.mirror import handle_event, mirror_inventory
from app.shopify.order_reconciliation import draft_payment
from app.shopify.outbox import alert, flush_one
from app.shopify.reconcile import reconcile
from app.shopify.refund_dispatch import process_one as process_refund_dispatch
from app.shopify.refunds import ShopifyRefundTransport
from app.shopify.webhooks import TASK_NAME, webhook_inbox

verify_startup()
app = Celery("orfate", broker=celery_broker_url())
app.conf.timezone = "UTC"
app.conf.broker_connection_timeout = 2
app.conf.broker_transport_options = {"socket_connect_timeout": 1, "socket_timeout": 2}
app.conf.beat_schedule = {
    "approval-deadlines": {
        "task": "app.tasks.approval_jobs",
        "schedule": 30.0,
        "options": {"expires": 25},
    },
    "shopify-writes": {
        "task": "app.tasks.shopify_writes",
        "schedule": 5.0,
        "options": {"expires": 4},
    },
    "shopify-checkout-drafts": {
        "task": "app.tasks.shopify_checkout_drafts",
        "schedule": 5.0,
        "options": {"expires": 4},
    },
    "shopify-refunds": {
        "task": "app.tasks.shopify_refunds",
        "schedule": 5.0,
        "options": {"expires": 4},
    },
    "shopify-fulfillments": {
        "task": "app.tasks.shopify_fulfillments",
        "schedule": 5.0,
        "options": {"expires": 4},
    },
    "shopify-hourly": {
        "task": "app.tasks.shopify_reconcile",
        "schedule": crontab(minute=12),
        "args": (False,),
    },
    "shopify-daily": {
        "task": "app.tasks.shopify_reconcile",
        "schedule": crontab(hour=9, minute=42),
        "args": (True,),
    },
    "guest-reading-retention": {
        "task": "app.tasks.purge_expired_readings",
        "schedule": crontab(hour=10, minute=15),
    },
    "profile-recycle-retention": {
        "task": "app.tasks.purge_expired_profiles",
        "schedule": crontab(hour=10, minute=20),
    },
    "anonymous-bag-retention": {
        "task": "app.tasks.purge_expired_anonymous_bags",
        "schedule": crontab(hour=10, minute=25),
    },
    "checkout-quote-retention": {
        "task": "app.tasks.purge_expired_checkout_quotes",
        "schedule": crontab(minute=30),
    },
    "expire-local-payments": {
        "task": "app.tasks.expire_local_payments",
        "schedule": crontab(minute="*/5"),
    },
    "clear-expired-packing-evidence": {
        "task": "app.tasks.clear_expired_packing_evidence",
        "schedule": crontab(hour=10, minute=35),
    },
    "confirm-local-deliveries": {
        "task": "app.tasks.confirm_local_deliveries",
        "schedule": crontab(minute=25),
    },
    "after-sales-evidence-retention": {
        "task": "app.tasks.purge_expired_aftersale_evidence",
        "schedule": crontab(hour=10, minute=40),
    },
    "current-demand-refresh": {
        "task": "app.tasks.refresh_current_demand",
        "schedule": crontab(minute="*/5"),
    },
    "element-change-scan": {
        "task": "app.tasks.scan_element_reminders",
        "schedule": crontab(hour=10, minute=5),
    },
    "element-change-email": {
        "task": "app.tasks.deliver_element_reminders",
        "schedule": crontab(minute="*/10"),
    },
    "klaviyo-suppression-poll": {
        "task": "app.tasks.sync_klaviyo_suppressions",
        "schedule": crontab(minute="*/15"),
    },
    "operational-reminders": {
        "task": "app.tasks.check_operational_reminders",
        "schedule": crontab(hour=10, minute=50),
    },
    "reading-interpretation": {
        "task": reading_ai.TASK_NAME,
        "schedule": 5.0,
        "options": {"expires": 5},
    },
}

_approval_service: ApprovalService | None = None


@after_setup_logger.connect
@after_setup_task_logger.connect
def _protect_celery_logs(**_kwargs):
    protect_logging()


def configure_approval_jobs(service: ApprovalService) -> None:
    global _approval_service
    _approval_service = service


@app.task(name=reading_ai.TASK_NAME, ignore_result=True)
def interpret_reading():
    if reading_ai.enabled() and os.environ.get("ORFATE_WORKER_DATABASE_URL"):
        reading_ai.run_one()


@app.task(
    name="app.tasks.purge_expired_readings",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
)
def purge_expired_readings():
    if not os.environ.get("ORFATE_WORKER_DATABASE_URL"):
        return
    with webhook_inbox(worker=True).engine.begin() as connection:
        connection.execute(text("SELECT public.purge_expired_readings()"))


@app.task(
    name="app.tasks.purge_expired_profiles",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    ignore_result=True,
)
def purge_expired_profiles():
    if not os.environ.get("ORFATE_WORKER_DATABASE_URL"):
        return
    with webhook_inbox(worker=True).engine.begin() as connection:
        connection.execute(text("SELECT public.purge_expired_profiles()"))


@app.task(
    name="app.tasks.purge_expired_aftersale_evidence",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    ignore_result=True,
)
def purge_expired_aftersale_evidence():
    if not local_aftersales_enabled() or not os.environ.get(
        "ORFATE_WORKER_DATABASE_URL"
    ):
        return
    with webhook_inbox(worker=True).engine.begin() as connection:
        connection.execute(
            text("DELETE FROM aftersale_evidence WHERE expires_at<=now()")
        )


@app.task(
    name="app.tasks.purge_expired_anonymous_bags",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    ignore_result=True,
)
def purge_expired_anonymous_bags():
    if not os.environ.get("ORFATE_WORKER_DATABASE_URL"):
        return
    with webhook_inbox(worker=True).engine.begin() as connection:
        connection.execute(text("SELECT public.purge_expired_anonymous_bags()"))


@app.task(
    name="app.tasks.purge_expired_checkout_quotes",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    ignore_result=True,
)
def purge_expired_checkout_quotes():
    if not os.environ.get("ORFATE_WORKER_DATABASE_URL"):
        return
    with webhook_inbox(worker=True).engine.begin() as connection:
        connection.execute(text("SELECT public.purge_expired_checkout_quotes()"))


@app.task(
    name="app.tasks.expire_local_payments",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    ignore_result=True,
)
def expire_local_payments():
    if not local_orders_enabled() or not os.environ.get("ORFATE_WORKER_DATABASE_URL"):
        return
    engine = webhook_inbox(worker=True).engine
    now = datetime.now(UTC)
    for _ in range(10):
        with engine.begin() as connection:
            if expire_pending(connection, now) < 50:
                return


@app.task(
    name="app.tasks.clear_expired_packing_evidence",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    ignore_result=True,
)
def clear_expired_packing_evidence():
    if os.environ.get("ORFATE_LOCAL_SHIPPING_ENABLED") != "true" or not os.environ.get(
        "ORFATE_WORKER_DATABASE_URL"
    ):
        return
    with webhook_inbox(worker=True).engine.begin() as connection:
        connection.execute(
            text("""
            UPDATE shipments SET packing_evidence_ref=NULL,updated_at=now(),version=version+1
            WHERE local_packing AND packing_evidence_ref IS NOT NULL AND packing_evidence_expires_at<=now()
        """)
        )


@app.task(
    name="app.tasks.confirm_local_deliveries",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    ignore_result=True,
)
def confirm_local_deliveries():
    if not local_holdings_enabled() or not os.environ.get("ORFATE_WORKER_DATABASE_URL"):
        return
    engine = webhook_inbox(worker=True).engine
    now, days = datetime.now(UTC), fallback_days()
    for _ in range(10):
        with engine.begin() as connection:
            if due_deliveries(connection, now, days) < 50:
                return


@app.task(name="app.tasks.refresh_current_demand", ignore_result=True)
def refresh_current_demand():
    if not outreach_config.enabled() or not os.environ.get(
        "ORFATE_WORKER_DATABASE_URL"
    ):
        return
    now = datetime.now(UTC)
    crypto = configured_crypto()
    with reading_ai.connect_worker() as db:
        due = current_demand.backlog(db, now)
    for profile_id in due:
        try:
            with reading_ai.connect_worker() as db:
                current_demand.refresh(db, crypto, profile_id, now)
        except ApiError as error:
            logging.getLogger(__name__).warning(
                "current_demand.refresh_failed %s", error.code
            )


@app.task(name="app.tasks.scan_element_reminders", ignore_result=True)
def scan_element_reminders():
    if not outreach_config.enabled() or not os.environ.get(
        "ORFATE_WORKER_DATABASE_URL"
    ):
        return
    now = datetime.now(UTC)
    for _ in range(10):
        with reading_ai.connect_worker() as db:
            if element_email.scan(db, now) < element_email.MAX_BATCH:
                return


@app.task(name="app.tasks.deliver_element_reminders", ignore_result=True)
def deliver_element_reminders():
    if not outreach_config.enabled() or not os.environ.get(
        "ORFATE_WORKER_DATABASE_URL"
    ):
        return
    now = datetime.now(UTC)
    crypto = configured_crypto()
    with reading_ai.connect_worker() as db:
        element_email.sync_contacts(db, crypto, now)
        owners = element_email.recipients(db, now)
    for owner in owners:
        try:
            with reading_ai.connect_worker() as db:
                element_email.deliver(db, crypto, owner, now)
        except (ApiError, ValueError) as error:
            logging.getLogger(__name__).warning(
                "element_email.delivery_failed %s",
                getattr(error, "code", type(error).__name__),
            )


@app.task(name="app.tasks.sync_klaviyo_suppressions", ignore_result=True)
def sync_klaviyo_suppressions():
    if (
        not outreach_config.enabled()
        or not outreach_config.klaviyo_enabled()
        or not os.environ.get("ORFATE_WORKER_DATABASE_URL")
    ):
        return
    now = datetime.now(UTC)
    try:
        with reading_ai.connect_worker() as db:
            element_email.sync_suppressions(db, now)
    except (ApiError, ValueError) as error:
        logging.getLogger(__name__).warning(
            "klaviyo.suppression_poll_failed %s",
            getattr(error, "code", type(error).__name__),
        )


def _evaluate_operational_reminders(connection, now: datetime) -> list[str]:
    """Emit deduplicated alerts when offsite backups or quarterly recovery drills are overdue."""
    from datetime import timedelta

    rows = {
        row[0]: row[1]
        for row in connection.execute(
            text(
                "SELECT setting_key, value FROM settings "
                "WHERE setting_key IN ('backup_status', 'media_backup_status', 'recovery_drill_last_at') "
                "AND deleted_at IS NULL"
            )
        ).all()
    }
    due_alerts: list[tuple[str, str, str]] = []
    for key, label in (
        ("backup_status", "database offsite backup"),
        ("media_backup_status", "media offsite backup"),
    ):
        info = rows.get(key)
        if not isinstance(info, dict):
            continue
        ts_raw = info.get("completed_at") or info.get("updated_at")
        if isinstance(ts_raw, str):
            try:
                completed = datetime.fromisoformat(ts_raw)
                if now - completed > timedelta(hours=36):
                    due_alerts.append(
                        (
                            f"overdue_{key}",
                            "urgent",
                            f"{label} has not completed within 36 hours.",
                        )
                    )
            except ValueError:
                pass

    drill = rows.get("recovery_drill_last_at")
    drill_ts = drill.get("completed_at") if isinstance(drill, dict) else drill
    if isinstance(drill_ts, str):
        try:
            last_drill = datetime.fromisoformat(drill_ts)
            if now - last_drill > timedelta(days=90):
                due_alerts.append(
                    (
                        "recovery_drill_due",
                        "important",
                        "Quarterly offline backup recovery drill is overdue (>90 days).",
                    )
                )
        except ValueError:
            pass

    created: list[str] = []
    for alert_type, severity, content in due_alerts:
        exists = connection.execute(
            text(
                "SELECT 1 FROM alerts WHERE type = :t AND status = 'open' AND deleted_at IS NULL LIMIT 1"
            ),
            {"t": alert_type},
        ).first()
        if not exists:
            connection.execute(
                text(
                    "INSERT INTO alerts (type, severity, content, status) VALUES (:t, :s, :c, 'open')"
                ),
                {"t": alert_type, "s": severity, "c": content},
            )
            created.append(alert_type)
    return created


@app.task(
    name="app.tasks.check_operational_reminders",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    ignore_result=True,
)
def check_operational_reminders():
    if not os.environ.get("ORFATE_WORKER_DATABASE_URL"):
        return
    engine = webhook_inbox(worker=True).engine
    with engine.begin() as connection:
        _evaluate_operational_reminders(connection, datetime.now(UTC))


@app.task(name="app.tasks.approval_jobs")
def approval_jobs():
    if _approval_service is not None:
        _approval_service.run_jobs()
        return
    dsn = os.environ.get("ORFATE_WORKER_DATABASE_URL")
    service = (
        configured_service(
            dsn,
            frozenset(
                {
                    "staff",
                    "staff_permissions",
                    "permission_templates",
                    "settings",
                    "alerts",
                    "approvals",
                    "approval_rules",
                    "products",
                    "variants",
                }
            ),
        )
        if dsn
        else None
    )
    if service is None:
        logging.getLogger(__name__).warning("approval.jobs_unconfigured")
        return
    with Redis.from_url(
        celery_broker_url(), socket_timeout=3, socket_connect_timeout=3
    ) as cache:
        approval_service(service, cache).run_jobs()


@app.task(
    name=TASK_NAME,
    bind=True,
    acks_late=True,
    reject_on_worker_lost=True,
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=5,
)
def shopify_webhook(self, delivery_id: str):
    inbox = webhook_inbox(worker=True)

    def verify_payment(shop, draft_id, resource):
        if shopify_configured() and shop == os.environ.get(
            "ORFATE_SHOPIFY_SHOP_DOMAIN"
        ):
            return draft_payment(configured_client(), draft_id, resource)

    try:
        inbox.process(
            delivery_id,
            handle_event,
            paid_handler=lambda connection, resource, reference: local_paid_event(
                connection, resource, reference, verify=verify_payment
            ),
            delivery_handler=carrier_update,
        )
    except ShopifyError as error:
        if error.retryable and self.request.retries + 1 < MAX_ATTEMPTS:
            raise self.retry(
                countdown=max(error.delay, 2**self.request.retries)
            ) from error
        with inbox.engine.begin() as connection:
            connection.execute(
                text("""
                UPDATE webhook_events SET status='failed',retry_count=:n,updated_at=now(),version=version+1
                WHERE event_id=:id AND status NOT IN ('processed','deferred','failed')
            """),
                {"id": delivery_id, "n": self.request.retries},
            )
            alert(
                connection,
                "shopify_webhook_failure",
                f"Shopify webhook processing stopped ({error.code}).",
            )


def shopify_configured():
    return os.environ.get("ORFATE_SHOPIFY_SHOP_DOMAIN") and (
        os.environ.get("ORFATE_SHOPIFY_ADMIN_TOKEN")
        or os.environ.get("ORFATE_SHOPIFY_CLIENT_ID")
    )


@app.task(name="app.tasks.shopify_writes")
def shopify_writes():
    if not shopify_configured():
        return
    engine = webhook_inbox(worker=True).engine
    client = configured_client()
    count_service = configured_service(
        os.environ["ORFATE_WORKER_DATABASE_URL"],
        frozenset({"variants", "stock_movements"}),
    )
    for _ in range(5):
        if not flush_one(
            engine,
            client,
            shop=os.environ["ORFATE_SHOPIFY_SHOP_DOMAIN"],
            count_service=count_service,
            on_count_stale=lambda connection, resource: mirror_inventory(
                connection, client, resource, attempts=1
            ),
        ):
            break


@app.task(name="app.tasks.shopify_checkout_drafts", ignore_result=True)
def shopify_checkout_drafts():
    if (
        os.environ.get("ORFATE_SHOPIFY_DRAFT_WORKER_ENABLED") != "true"
        or not os.environ.get("ORFATE_WORKER_DATABASE_URL")
        or not shopify_configured()
    ):
        return
    adapter = ShopifyDraftTransport(
        configured_client(), invoice_host=os.environ.get("ORFATE_SHOPIFY_INVOICE_HOST")
    )
    engine = webhook_inbox(worker=True).engine
    shop = os.environ["ORFATE_SHOPIFY_SHOP_DOMAIN"]
    process_close_one(engine, adapter, shop=shop)
    process_draft_dispatch(
        engine,
        adapter,
        configured_crypto(),
        shop=shop,
    )


@app.task(name="app.tasks.shopify_refunds", ignore_result=True)
def shopify_refunds():
    if (
        os.environ.get("ORFATE_SHOPIFY_REFUND_WORKER_ENABLED") != "true"
        or not os.environ.get("ORFATE_WORKER_DATABASE_URL")
        or not shopify_configured()
    ):
        return
    process_refund_dispatch(
        webhook_inbox(worker=True).engine,
        ShopifyRefundTransport(configured_client()),
        shop=os.environ["ORFATE_SHOPIFY_SHOP_DOMAIN"],
    )


@app.task(name="app.tasks.shopify_fulfillments", ignore_result=True)
def shopify_fulfillments():
    if (
        not fulfillment_enabled()
        or not os.environ.get("ORFATE_WORKER_DATABASE_URL")
        or not shopify_configured()
    ):
        return
    process_fulfillment_dispatch(
        webhook_inbox(worker=True).engine,
        ShopifyFulfillmentTransport(configured_client()),
        shop=os.environ["ORFATE_SHOPIFY_SHOP_DOMAIN"],
    )


@app.task(name="app.tasks.shopify_reconcile", bind=True, max_retries=4)
def shopify_reconcile(self, full):
    if not shopify_configured():
        return
    try:
        reconcile(webhook_inbox(worker=True).engine, configured_client(), full=full)
    except ShopifyError as error:
        if error.retryable:
            raise self.retry(
                countdown=max(error.delay, 5 * 2**self.request.retries)
            ) from error
        raise
