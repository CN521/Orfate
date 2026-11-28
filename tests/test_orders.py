import base64
import hmac
import json
from datetime import UTC, datetime, timedelta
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


@pytest.mark.parametrize("zero_refund", [False, True])
def test_paid_shopify_cancel_finishes_only_after_refund_and_remote_close(
    local_orders, database, monkeypatch, zero_refund
):
    from refund_workflow_fixtures import refundable_order

    from app.core.errors import ApiError
    from app.orders import packing
    from app.shopify.refunds import CANCEL, CREATE

    (call, item, variant), pay, _ = local_orders
    customer = sample.workflow.onboard(call)
    order = order_for(call, item, customer=customer)
    pay(order, uuid4().int % 10**16 + 10**16)
    no = order["order_no"]
    amount = order["totals"]["total_minor"]
    fee = amount if zero_refund else 525
    monkeypatch.setenv("ORFATE_SHOPIFY_REFUND_WORKER_ENABLED", "true")
    monkeypatch.setenv("ORFATE_LOCAL_CANCEL_FREE_PER_MONTH", "0")
    monkeypatch.setenv("ORFATE_LOCAL_CANCEL_FEE_MINOR", str(fee))

    def stock():
        with psycopg.connect(database, user="postgres") as db:
            return db.execute(
                "SELECT available_quantity FROM variants WHERE id=%s", (variant,)
            ).fetchone()[0]

    paid_stock = stock()
    with refundable_order(database, no) as remote:
        path = f"/orders/{no}/cancel"
        denied = call(path, customer=customer, values={})
        assert denied.json()["error"]["details"]["fee_minor"] == fee
        for key in ("refund-cancel-1", "refund-cancel-1", "refund-cancel-2"):
            requested = sample.ok(
                call(
                    path,
                    key=key,
                    customer=customer,
                    values={"confirmed_fee_minor": fee},
                )
            )
            assert (
                requested["status"] == "paid"
                and requested["cancellation_pending"]
                and not requested["can_cancel"]
            )
        assert remote.record()["amount_minor"] == amount - fee
        assert stock() == paid_stock
        with (
            psycopg.connect(database, user="postgres", row_factory=dict_row) as db,
            pytest.raises(ApiError, match="unavailable for packing"),
        ):
            packing.begin(db, packing.order(db, no, lock=True), 1)

        assert remote.process()
        if not zero_refund:
            assert remote.process() and remote.record()["state"] == "pending"
            assert remote.record()["refund_minor"] == 0 and stock() == paid_stock
            remote.status = "SUCCESS"
            remote.due()
            assert remote.process()
        assert (
            remote.record()["state"] == "closing"
            and remote.record()["refund_minor"] == amount - fee
        )
        assert remote.record()["order_status"] == "paid" and stock() == paid_stock

        remote.cancel_timeout = True
        assert remote.process() and remote.record()["state"] == "close_wait"
        remote.due()
        assert remote.process() and remote.record()["order_status"] == "paid"
        assert stock() == paid_stock
        remote.cancelled = True
        remote.due()
        assert remote.process() and not remote.process()
        assert remote.record()["state"] == "closed" and stock() == paid_stock + 1
        final = sample.ok(call(f"/orders/{no}", customer=customer))
        assert final["status"] == "cancelled" and final["refund_minor"] == amount - fee
        assert not final["cancellation_pending"]
        assert [query for query, _ in remote.calls].count(CREATE) == (
            0 if zero_refund else 1
        )
        assert [query for query, _ in remote.calls].count(CANCEL) == 1


def test_hourly_order_recovery_reuses_stock_and_requires_draft_and_money(
    local_orders, database, monkeypatch
):
    from app import tasks
    from app.shopify.drafts import LocalDraftTransport
    from app.shopify.order_reconciliation import DRAFT_PAYMENT, ORDER_LIST
    from app.shopify.reconcile import reconcile
    from app.shopify.webhooks import webhook_inbox

    (call, item, variant), pay, expire = local_orders
    simulated_create = LocalDraftTransport.execute

    def test_draft(transport, query, variables, *, attempts):
        result = simulated_create(transport, query, variables, attempts=attempts)
        result["draftOrderCreate"]["draftOrder"]["id"] = (
            f"gid://shopify/DraftOrder/{uuid4().int % 10**16 + 10**16}"
        )
        return result

    monkeypatch.setattr(LocalDraftTransport, "execute", test_draft)
    buyer = sample.workflow.onboard(call)
    cases = ("paid", "wrong_amount", "wrong_currency", "wrong_draft", "expired")
    orders = {case: order_for(call, item, customer=buyer) for case in cases}
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            "UPDATE orders SET payment_due_at=now()-interval '1 second' WHERE order_no=%s",
            (orders["expired"]["order_no"],),
        )
        refs = dict(
            db.execute(
                "SELECT order_no,shopify_draft_order_id FROM orders WHERE order_no=ANY(%s)",
                ([order["order_no"] for order in orders.values()],),
            ).fetchall()
        )
    expire()

    def bag(amount, currency="USD"):
        return {"presentmentMoney": {"amount": amount, "currencyCode": currency}}

    remote_ids = {case: uuid4().int % 10**16 + 10**16 for case in cases}
    pages_seen = []
    drafts_seen = []
    nodes, drafts = [], {}
    for case, order in orders.items():
        ref = order["order_no"]
        resource = f"gid://shopify/Order/{remote_ids[case]}"
        nodes.append({"id": resource, "tags": [order["group_no"], ref]})
        total = order["totals"]["total_minor"] + (1 if case == "wrong_amount" else 0)
        amount = f"{total // 100}.{total % 100:02}"
        money = bag(amount, "CAD" if case == "wrong_currency" else "USD")
        draft = refs[ref]
        drafts[draft] = {
            "id": draft,
            "order": {
                "id": "gid://shopify/Order/999" if case == "wrong_draft" else resource,
                "displayFinancialStatus": "PAID",
                "cancelledAt": None,
                "currentTotalPriceSet": money,
                "totalReceivedSet": money,
                "totalRefundedSet": bag("0.00"),
            },
        }
    nodes.append({"id": "gid://shopify/Order/123", "tags": ["unrelated-order"]})

    class Shop:
        def execute(self, query, variables, **kwargs):
            if query == ORDER_LIST:
                assert variables["filter"].startswith("updated_at:>='")
                assert variables["filter"].endswith(" financial_status:paid")
                pages_seen.append(variables["after"])
                has_more = variables["after"] is None
                return {
                    "orders": {
                        "nodes": nodes[:2] if has_more else nodes[2:],
                        "pageInfo": {"hasNextPage": has_more, "endCursor": "test-next"},
                    }
                }
            if query == DRAFT_PAYMENT:
                draft = variables["id"]
                drafts_seen.append(draft)
                return {"draftOrder": drafts[draft]}
            for kind, operation in (
                ("products", "ListProducts"),
                ("customers", "ListCustomers"),
                ("discountNodes", "ListDiscounts"),
            ):
                if query.startswith("query " + operation):
                    return {kind: {"nodes": [], "pageInfo": {"hasNextPage": False}}}
            if query.startswith("query InventoryMirror"):
                return {
                    "inventoryItem": {
                        "inventoryLevels": {
                            "nodes": [],
                            "pageInfo": {"hasNextPage": False},
                        }
                    }
                }
            if query.startswith("query ProductMirror"):
                return {"product": None}
            if query.startswith("query DiscountMirror"):
                return {"discountNode": None}
            raise AssertionError(query)

    shop = Shop()
    engine = webhook_inbox(worker=True).engine
    monkeypatch.delenv("ORFATE_SHOPIFY_ORDER_RECONCILIATION_ENABLED", raising=False)
    reconcile(engine, shop, now=datetime.now(UTC) - timedelta(hours=1))
    assert not pages_seen and not drafts_seen
    monkeypatch.setattr(tasks, "configured_client", lambda: shop)
    monkeypatch.setenv("ORFATE_SHOPIFY_ADMIN_TOKEN", "order-reconcile-fixture")
    monkeypatch.setenv("ORFATE_SHOPIFY_ORDER_RECONCILIATION_ENABLED", "true")
    tasks.shopify_reconcile.run(False)
    assert pages_seen == [None, "test-next"]
    assert (
        len(drafts_seen) == 4 and refs[orders["expired"]["order_no"]] not in drafts_seen
    )

    def status(case):
        return sample.ok(call("/orders/" + orders[case]["order_no"], customer=buyer))[
            "status"
        ]

    for case in cases:
        assert status(case) == {
            "paid": "paid",
            "expired": "cancelled",
        }.get(case, "pending_payment")
    pay(orders["paid"], remote_ids["paid"])
    reconcile(engine, shop, now=datetime.now(UTC) + timedelta(hours=1))
    assert pages_seen == [None, "test-next"] * 2
    assert drafts_seen.count(refs[orders["paid"]["order_no"]]) == 1

    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT quantity_delta FROM stock_movements WHERE variant_id=%s", (variant,)
        ).fetchall() == [(-1,)]
        messages = [
            f"Order {orders[case]['order_no']} needs payment reconciliation review."
            for case in cases
            if case != "paid"
        ]
        found = db.execute(
            "SELECT content FROM alerts WHERE type='local_order_payment_conflict' AND content=ANY(%s)",
            (messages,),
        ).fetchall()
        assert sorted(record[0] for record in found) == sorted(messages)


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
