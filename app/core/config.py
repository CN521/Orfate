import os


def celery_broker_url() -> str:
    url = os.environ.get("ORFATE_CELERY_BROKER_URL")
    if not url:
        raise RuntimeError("ORFATE_CELERY_BROKER_URL is required")
    return url
