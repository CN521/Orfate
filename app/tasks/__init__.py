import logging
import os

from celery import Celery
from celery.signals import after_setup_logger, after_setup_task_logger
from redis import Redis
from sqlalchemy.exc import OperationalError

from app.admin.runtime import configured_service
from app.admin_system.approvals import ApprovalService
from app.admin_system.governance import approval_service
from app.algorithms.reference import verify_startup
from app.core.config import celery_broker_url
from app.core.logging import protect_logging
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
}

_approval_service: ApprovalService | None = None


@after_setup_logger.connect
@after_setup_task_logger.connect
def _protect_celery_logs(**_kwargs):
    protect_logging()


def configure_approval_jobs(service: ApprovalService) -> None:
    global _approval_service
    _approval_service = service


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
    acks_late=True,
    reject_on_worker_lost=True,
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=5,
)
def shopify_webhook(delivery_id: str):
    webhook_inbox(worker=True).process(delivery_id)
