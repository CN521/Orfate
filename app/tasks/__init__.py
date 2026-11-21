import logging

from celery import Celery
from celery.signals import after_setup_logger, after_setup_task_logger

from app.admin_system.approvals import ApprovalService
from app.core.config import celery_broker_url
from app.core.logging import protect_logging

app = Celery("orfate", broker=celery_broker_url())
app.conf.timezone = "UTC"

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
