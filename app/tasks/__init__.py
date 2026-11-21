from celery import Celery

from app.core.config import celery_broker_url

app = Celery("orfate", broker=celery_broker_url())
app.conf.timezone = "UTC"
