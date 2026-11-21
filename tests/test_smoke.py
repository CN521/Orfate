import pytest
from fastapi.testclient import TestClient

from app import admin, intake, storefront
from app.core.config import celery_broker_url


@pytest.mark.parametrize("entrypoint", [storefront, admin, intake])
def test_health_check(entrypoint):
    client = TestClient(entrypoint.app)
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert client.get("/docs").status_code == 404
    if entrypoint is not storefront:
        assert client.post("/webhooks/shopify").status_code == 404
        assert client.get("/proxy/v1/ping").status_code == 404


def test_celery_broker_is_required(monkeypatch):
    monkeypatch.delenv("ORFATE_CELERY_BROKER_URL", raising=False)
    with pytest.raises(RuntimeError, match="ORFATE_CELERY_BROKER_URL"):
        celery_broker_url()


def test_celery_broker_comes_from_environment(monkeypatch):
    url = "redis://localhost:6379/2"
    monkeypatch.setenv("ORFATE_CELERY_BROKER_URL", url)
    assert celery_broker_url() == url
