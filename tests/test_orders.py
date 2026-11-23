import base64
import hmac
import json
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
import pytest
import test_checkout as sample
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.shopify import routes
from app.storefront import app
from tools.audit_order_retention import findings

readings = sample.readings
checkout = sample.checkout
EMAIL = "orders-fixture@example.test"
SECRET = b"local-order-webhook-fixture"


@pytest.fixture
def local_orders(checkout, monkeypatch):
    from app.tasks import expire_local_payments, shopify_webhook

    monkeypatch.setenv("ORFATE_LOCAL_ORDERS_ENABLED", "true")
    monkeypatch.setenv("ORFATE_SHOPIFY_WEBHOOK_SECRET", SECRET.decode())
    queued = []
    monkeypatch.setattr(routes, "_publish", queued.append)
    client = TestClient(app)

    def pay(order, key, *, valid=True):
        body = json.dumps(
            {
                "id": key,
                "financial_status": "paid",
                "tags": order["group_no"] + ", " + order["order_no"],
                "email": "do-not-store@example.test",
            }
        ).encode()
        delivery = uuid4().hex
        signature = hmac.digest(SECRET, body if valid else b"wrong", "sha256")
        reply = client.post(
            "/webhooks/shopify",
            content=body,
            headers={
                "X-Shopify-Topic": "orders/paid",
                "X-Shopify-WebHook-Id": delivery,
                "X-Shopify-Shop-Domain": sample.workflow.SHOP,
                "X-Shopify-Hmac-Sha256": base64.b64encode(signature).decode(),
            },
        )
        if valid:
            assert reply.status_code == 200 and queued.pop(0) == delivery
            shopify_webhook.run(delivery)
        else:
            assert reply.status_code == 401 and not queued
        return delivery

    yield checkout, pay, expire_local_payments.run
    client.close()


def order_for(call, item, *, customer=None):
    if customer:
        actor = {"customer": customer}
        sample.ok(call("/cart", values=item, **actor))
    else:
        actor = sample.setup_guest(call, item)
    quote = sample.ok(
        call("/checkout/quote", values=sample.DETAILS | {"email": EMAIL}, **actor)
    )
    return sample.ok(
        call(
            "/checkout",
            values={
                "quote_id": quote["quote_id"],
                "recipients_confirmed": True,
            },
            **actor,
        )
    )


def test_payment_lookup_claim_holdings_and_confirmed_refund(
    local_orders, database, monkeypatch
):
    (call, item, variant), pay, _ = local_orders
    order = order_for(call, item)
    path = f"/orders/{order['order_no']}"
    customer = sample.workflow.onboard(call)
    stranger = sample.workflow.onboard(call)
    assert call(path, customer=customer).status_code == 404
    assert call("/orders").status_code == 401
    pay(order, 775533, valid=False)
    pay(order, 775533)
    pay(order, 775533)
    lookup = {"order_no": order["order_no"], "email": EMAIL.upper()}
    summary = sample.ok(call("/orders/lookup", values=lookup))
    assert summary["status"] == "paid" and summary["paid_at"]
    assert "items" not in summary and "payment_url" not in summary
    assert (
        call("/orders/lookup", values=lookup | {"email": "wrong@example.test"}).json()
        == call("/orders/lookup", values=lookup | {"order_no": "OF-" + "A" * 32}).json()
    )
    for _ in range(2):
        assert sample.ok(call("/orders/lookup", values=lookup))["status"] == "paid"
    assert call("/orders/lookup", values=lookup).status_code == 429
    assert sample.ok(call("/orders", customer=customer))["orders"] == []
    monkeypatch.setenv("ORFATE_LOCAL_VERIFIED_ORDER_CUSTOMER_ID", customer)
    monkeypatch.setenv("ORFATE_LOCAL_VERIFIED_ORDER_EMAIL", EMAIL)
    assert call(path, customer=stranger).status_code == 404
    sample.ok(call("/me", customer=customer))
    assert (
        sample.ok(call("/orders", customer=customer))["orders"][0]["order_no"]
        == order["order_no"]
    )
    detail = sample.ok(call(path, customer=customer))
    assert detail["items"][0]["paid_minor"] == 8800
    assert detail["holding"]["include_when_delivered"] is None
    sample.ok(
        call(
            path + "/holding",
            customer=customer,
            method="PATCH",
            values={"include_when_delivered": True},
        )
    )
    assert sample.ok(call(path, customer=customer))["holding"]["include_when_delivered"]
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT available_quantity FROM variants WHERE id=%s", (variant,)
        ).fetchone() == (4,)
        assert db.execute(
            "SELECT reason,quantity_delta FROM stock_movements WHERE variant_id=%s",
            (variant,),
        ).fetchall() == [("order_paid", -1)]

    monkeypatch.setenv("ORFATE_LOCAL_CANCEL_FREE_PER_MONTH", "0")
    fee = call(path + "/cancel", values={}, customer=customer).json()["error"]
    assert fee["code"] == "cancel_fee_required" and fee["details"]["fee_minor"] == 500
    body = {"confirmed_fee_minor": 500}
    cancelled = sample.ok(
        call(path + "/cancel", values=body, customer=customer, key="cancel-paid")
    )
    assert cancelled == sample.ok(
        call(path + "/cancel", values=body, customer=customer, key="cancel-paid")
    )
    assert cancelled["refund_minor"] == detail["totals"]["total_minor"] - 500
    assert cancelled["status"] == "cancelled" and cancelled["holding"] is None
    pay(order, 775533)
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT available_quantity FROM variants WHERE id=%s", (variant,)
        ).fetchone() == (5,)
        assert db.execute(
            "SELECT reason,quantity_delta FROM stock_movements WHERE variant_id=%s ORDER BY id",
            (variant,),
        ).fetchall() == [("order_paid", -1), ("order_cancelled", 1)]
    with psycopg.connect(database, user="role_worker", row_factory=dict_row) as db:
        assert not any(row["order_no"] == order["order_no"] for row in findings(db))


def test_expiry_and_unpaid_cancel_release_holds_without_refund(local_orders, database):
    (call, item, variant), pay, expire = local_orders
    customer = sample.workflow.onboard(call)
    expiring = order_for(call, item, customer=customer)
    manual = order_for(call, item, customer=customer)
    manual_path = f"/orders/{manual['order_no']}/cancel"
    assert (
        sample.ok(call(manual_path, values={}, customer=customer))["refund_minor"] == 0
    )
    now = datetime.now(UTC)
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            "UPDATE orders SET payment_due_at=%s WHERE order_no=%s",
            (now, expiring["order_no"]),
        )
    expire()
    expire()
    delivery = pay(expiring, 775534)
    detail = sample.ok(call(f"/orders/{expiring['order_no']}", customer=customer))
    assert (
        detail["status"] == "cancelled"
        and detail["cancellation_reason"] == "payment_expired"
    )
    assert (
        not detail["can_cancel"]
        and not detail["refund_minor"]
        and not detail["payment_url"]
    )
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT status FROM webhook_events WHERE event_id=%s", (delivery,)
        ).fetchone() == ("deferred",)
        assert db.execute(
            "SELECT shopify_draft_order_id FROM orders WHERE order_no IN (%s,%s)",
            (manual["order_no"], expiring["order_no"]),
        ).fetchall() == [(None,), (None,)]
        assert db.execute(
            "SELECT available_quantity FROM variants WHERE id=%s", (variant,)
        ).fetchone() == (5,)
        assert not db.execute(
            "SELECT 1 FROM stock_movements WHERE variant_id=%s", (variant,)
        ).fetchone()
    sample.ok(call("/cart", values=item | {"quantity": 5}, customer=customer))
    assert (
        sample.ok(call("/checkout/quote", values=sample.DETAILS, customer=customer))[
            "items"
        ][0]["quantity"]
        == 5
    )
