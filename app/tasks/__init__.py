import logging

from celery import Celery
from celery.signals import after_setup_logger, after_setup_task_logger
from sqlalchemy.exc import OperationalError

from app.admin_system.approvals import ApprovalService
from app.algorithms.reference import verify_startup
from app.core.config import celery_broker_url
from app.core.logging import protect_logging
from app.shopify.webhooks import TASK_NAME, webhook_inbox

verify_startup()
app = Celery("orfate", broker=celery_broker_url())
app.conf.timezone = "UTC"
app.conf.broker_connection_timeout = 2
app.conf.broker_transport_options = {"socket_connect_timeout": 1, "socket_timeout": 2}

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
    if _approval_service is None:
        logging.getLogger(__name__).warning("approval.jobs_unconfigured")
        return
    _approval_service.run_jobs()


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
