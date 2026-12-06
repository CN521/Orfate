import base64
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from app.shopify import mirror, routes, topics
from app.storefront import app

SHOP = "orfate-compliance.myshopify.com"
SECRET = b"compliance-webhook-fixture"


def _signed_headers(body: bytes, topic: str, webhook_id: str) -> dict[str, str]:
    digest = base64.b64encode(hmac.new(SECRET, body, hashlib.sha256).digest()).decode()
    return {
        "x-shopify-hmac-sha256": digest,
        "x-shopify-shop-domain": SHOP,
        "x-shopify-topic": topic,
        "x-shopify-webhook-id": webhook_id,
        "content-type": "application/json",
    }


def test_compliance_topics_extract_non_pii_gids():
    assert (
        topics.resource(
            "customers/data_request",
            {
                "shop_id": 123,
                "customer": {"id": 998877, "email": "private@example.com"},
                "orders_requested": [1, 2],
            },
        )
        == "gid://shopify/Customer/998877"
    )
    assert (
        topics.resource(
            "customers/redact",
            {"shop_id": 123, "customer": {"id": 445566, "phone": "+15551234567"}},
        )
        == "gid://shopify/Customer/445566"
    )
    assert (
        topics.resource("shop/redact", {"shop_id": 778899, "shop_domain": SHOP})
        == "gid://shopify/Shop/778899"
    )
    with pytest.raises(ValueError):
        topics.resource("customers/redact", {"customer": {}})
    with pytest.raises(ValueError):
        topics.resource("shop/redact", {})


def test_compliance_webhook_route_verifies_hmac_and_drops_pii(monkeypatch):
    monkeypatch.setenv("ORFATE_SHOPIFY_WEBHOOK_SECRET", SECRET.decode())
    monkeypatch.setenv("ORFATE_SHOPIFY_SHOP_DOMAIN", SHOP)
    recorded = []

    def fake_accept(delivery_id, topic, source_event=None, resource_gid=None, *_rest):
        recorded.append((delivery_id, topic, resource_gid))

    monkeypatch.setattr(routes, "accept_webhook", fake_accept)
    client = TestClient(app)

    for idx, (topic, payload, expected_gid) in enumerate(
        (
            (
                "customers/data_request",
                {"shop_id": 11, "customer": {"id": 222, "email": "pii@example.com"}},
                "gid://shopify/Customer/222",
            ),
            (
                "customers/redact",
                {"shop_id": 11, "customer": {"id": 333, "email": "pii2@example.com"}},
                "gid://shopify/Customer/333",
            ),
            (
                "shop/redact",
                {"shop_id": 444, "shop_domain": SHOP},
                "gid://shopify/Shop/444",
            ),
        ),
        start=1,
    ):
        raw = json.dumps(payload).encode()
        resp = client.post(
            "/webhooks/shopify",
            content=raw,
            headers=_signed_headers(raw, topic, f"wh-comp-{idx}"),
        )
        assert resp.status_code == 200
        assert recorded[-1] == (f"wh-comp-{idx}", topic, expected_gid)
        assert "pii@" not in str(recorded[-1])

    # Invalid HMAC must be rejected with 401
    bad = client.post(
        "/webhooks/shopify",
        content=b'{"shop_id":444}',
        headers={
            "x-shopify-hmac-sha256": base64.b64encode(b"0" * 32).decode(),
            "x-shopify-shop-domain": SHOP,
            "x-shopify-topic": "shop/redact",
            "x-shopify-webhook-id": "wh-bad-1",
        },
    )
    assert bad.status_code == 401


def test_handle_compliance_emits_deduped_alerts_and_revokes_redact_consent():
    executed = []

    class FakeConn:
        def __init__(self, *, customer_id=None, alert_exists=False):
            self.customer_id = customer_id
            self.alert_exists = alert_exists

        def execute(self, stmt, params=None):
            executed.append((str(stmt), params))

        def scalar(self, stmt, params=None):
            sql = str(stmt)
            if "FROM customers" in sql:
                return self.customer_id
            if "FROM alerts" in sql:
                return 1 if self.alert_exists else None
            return None

    conn = FakeConn(customer_id=42, alert_exists=False)
    assert (
        mirror.handle_event(conn, "customers/redact", "gid://shopify/Customer/333")
        == "processed"
    )
    assert any("INSERT INTO consents" in sql for sql, _ in executed)
    assert any("UPDATE outreach_contacts" in sql for sql, _ in executed)
    assert any("INSERT INTO alerts" in sql for sql, _ in executed)

    # Replay with existing open alert must not insert duplicate alert
    executed.clear()
    dup_conn = FakeConn(customer_id=None, alert_exists=True)
    assert (
        mirror.handle_event(dup_conn, "shop/redact", "gid://shopify/Shop/444")
        == "processed"
    )
    assert not any("INSERT INTO alerts" in sql for sql, _ in executed)
