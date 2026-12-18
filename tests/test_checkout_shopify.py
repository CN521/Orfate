import json
from datetime import UTC, datetime

import httpx
import psycopg
import pytest
import test_checkout as sample
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from sqlalchemy import URL, create_engine
from test_shopify_drafts import bag, calculation, creation, results

from app.core.reading_crypto import configured_crypto
from app.orders.lifecycle import expire_pending, local_paid_event
from app.shopify import draft_dispatch as dispatch
from app.shopify.client import ShopifyClient
from app.shopify.draft_orders import (
    CALCULATE,
    CLOSE_ORDERS,
    CREATE,
    DELETE,
    LOOKUP,
    STATE,
    ShopifyDraftTransport,
)
from app.shopify.order_reconciliation import DRAFT_PAYMENT, draft_payment

readings = sample.readings
checkout = sample.checkout


@pytest.fixture
def async_checkout(checkout, database, monkeypatch):
    monkeypatch.setenv("ORFATE_SHOPIFY_DRAFT_CHECKOUT_ENABLED", "true")
    monkeypatch.setenv("ORFATE_LOCAL_ORDERS_ENABLED", "true")
    call, item, variant = checkout
    shop = sample.workflow.SHOP
    owner = {"customer": "10001"}
    sample.ok(call("/cart", values=item, **owner))
    quote = sample.ok(call("/checkout/quote", values=sample.DETAILS, **owner))
    body = {"quote_id": quote["quote_id"], "recipients_confirmed": True}
    reply = call("/checkout", key="shopify-submit", values=body, **owner)
    assert reply.status_code == 202, reply.json()
    order = reply.json()
    assert order["payment_state"] == "preparing" and order["payment_url"] is None
    assert call("/checkout", key="shopify-submit", values=body, **owner).json() == order
    assert call("/checkout", values=body, **owner).json() == order
    assert sample.ok(call("/cart", **owner))["items"] == []
    assert (
        call(
            "/checkout/payment", quote_id=quote["quote_id"], customer="10002"
        ).status_code
        == 404
    )
    assert (
        call("/checkout/preview", order=order["order_no"], **owner).status_code == 404
    )
    totals = {
        "totalLineItemsPriceSet": bag("88"),
        "totalShippingPriceSet": bag("8"),
        "totalDiscountsSet": bag("0"),
        "totalTaxSet": bag("4.80"),
        "totalPriceSet": bag("100.80"),
    }
    with psycopg.connect(database, user="postgres") as db:
        order_id, reservations = db.execute(
            """
            SELECT o.id,(SELECT count(*) FROM checkout_reservations r WHERE r.order_id=o.id)
            FROM orders o JOIN shopify_checkout_drafts d ON d.order_id=o.id WHERE o.order_no=%s
        """,
            (order["order_no"],),
        ).fetchone()
        assert reservations == 1
    observed = totals | {
        "id": f"gid://shopify/DraftOrder/{order_id}",
        "tags": [order["order_no"], order["group_no"]],
        "status": "OPEN",
        "order": None,
        "invoiceUrl": f"https://{shop}/checkouts/fixture-{order_id}",
        "reserveInventoryUntil": datetime.fromisoformat(order["payment_due_at"])
        .replace(microsecond=0)
        .isoformat(),
    }
    replies = {
        CALCULATE: calculation(totals),
        CREATE: creation(observed),
        STATE: {"draftOrder": observed},
        LOOKUP: results([observed]),
        DELETE: {"draftOrderDelete": {"deletedId": observed["id"], "userErrors": []}},
        CLOSE_ORDERS: {"orders": {"nodes": [], "pageInfo": {"hasNextPage": False}}},
    }
    calls = []

    def respond(request):
        body = json.loads(request.content)
        key = body["query"]
        calls.append(key)
        reply = replies[key]
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(200, json={"data": reply})

    config = conninfo_to_dict(database)
    engine = create_engine(
        URL.create(
            "postgresql+psycopg",
            username="role_worker",
            host=config["host"],
            port=int(config["port"]),
            database=config["dbname"],
        )
    )
    client = ShopifyClient(
        shop, token="fixture", transport=httpx.MockTransport(respond)
    )
    adapter = ShopifyDraftTransport(client)

    def status():
        return sample.ok(call("/checkout/payment", quote_id=quote["quote_id"], **owner))

    def cancel():
        return sample.ok(
            call(
                f"/orders/{order['order_no']}/cancel",
                key="shopify-cancel",
                values={},
                **owner,
            )
        )

    def send():
        return dispatch.process_one(engine, adapter, configured_crypto(), shop=shop)

    def close():
        return dispatch.process_close_one(engine, adapter, shop=shop)

    def saved():
        with psycopg.connect(database, user="postgres", row_factory=dict_row) as db:
            return db.execute(
                """
                SELECT o.status,o.draft_close_reason,o.cancellation_reason,o.shopify_draft_order_id,
                    o.shopify_order_id,d.state,d.request_enc
                FROM orders o JOIN shopify_checkout_drafts d ON d.order_id=o.id WHERE o.id=%s
            """,
                (order_id,),
            ).fetchone()

    yield (
        status,
        cancel,
        send,
        close,
        saved,
        calls,
        replies,
        engine,
        order_id,
        observed,
        adapter,
        variant,
    )
    engine.dispose()


def make_due(database, order_id):
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            "UPDATE shopify_checkout_drafts SET not_before=now() WHERE order_id=%s",
            (order_id,),
        )


def test_public_checkout_polls_payment_link_and_cancels_confirmed_draft(
    async_checkout, database
):
    status, cancel, send, close, saved, calls, _, _, order_id, observed, *_ = (
        async_checkout
    )
    assert send()
    assert (
        status()["payment_state"] == "ready"
        and status()["payment_url"] == observed["invoiceUrl"]
    )
    requested = cancel()
    assert requested["cancellation_pending"] and requested["payment_url"] is None
    assert status()["payment_state"] == "closing" and status()["payment_url"] is None
    assert calls == [CALCULATE, CREATE]
    assert close()
    assert saved()["state"] == "delete_confirmed" and not close()
    make_due(database, order_id)
    assert close()
    assert saved()["state"] == "close_check" and status()["payment_state"] == "closing"
    assert not close()
    make_due(database, order_id)
    assert close()
    assert not close()
    assert status()["payment_state"] == "closed"
    assert saved()["status"] == "cancelled" and saved()["state"] == "closed"
    assert saved()["cancellation_reason"] == "customer_requested"
    assert cancel()["status"] == "cancelled"
    assert calls == [CALCULATE, CREATE, STATE, DELETE, CLOSE_ORDERS, CLOSE_ORDERS]


def test_customer_can_close_queued_unsent_order_without_shopify(async_checkout):
    status, cancel, send, close, saved, calls, *_ = async_checkout
    assert cancel()["cancellation_pending"]
    assert not send()
    assert close()
    assert status()["payment_state"] == "closed" and saved()["request_enc"] is None
    assert calls == []


def test_expiry_waits_for_remote_closure_and_keeps_the_hold(
    async_checkout, checkout, database
):
    status, _, send, close, saved, calls, replies, engine, order_id, observed, *_ = (
        async_checkout
    )
    assert send()
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            "UPDATE orders SET payment_due_at=now()-interval '1 second' WHERE id=%s",
            (order_id,),
        )
        db.execute(
            "UPDATE checkout_reservations SET expires_at=now()-interval '1 second' WHERE order_id=%s",
            (order_id,),
        )
    with engine.begin() as connection:
        assert expire_pending(connection, datetime.now(UTC)) == 1
    assert status()["payment_state"] == "closing"
    replies[DELETE] = httpx.ReadTimeout("synthetic delete timeout")
    assert close()
    assert (
        saved()["status"] == "pending_payment"
        and saved()["cancellation_reason"] is None
    )
    make_due(database, order_id)
    replies[STATE] = {
        "draftOrder": observed
        | {"status": "COMPLETED", "order": {"id": "gid://shopify/Order/99"}}
    }
    assert close()
    assert status()["payment_state"] == "review" and status()["payment_url"] is None
    assert (
        saved()["status"] == "pending_payment"
        and saved()["draft_close_reason"] == "payment_expired"
    )
    call, item, _ = checkout
    other = sample.setup_guest(call, item, quantity=5)
    reply = call("/checkout/quote", values=sample.DETAILS, **other)
    assert reply.status_code == 409 and reply.json()["error"]["code"] == "out_of_stock"
    assert calls == [CALCULATE, CREATE, STATE, DELETE, STATE]


def test_linked_order_found_after_draft_deletion_prevents_closure(
    async_checkout, database
):
    status, cancel, send, close, saved, calls, replies, _, order_id, observed, *_ = (
        async_checkout
    )
    assert send()
    assert cancel()["cancellation_pending"]
    assert close()
    make_due(database, order_id)
    assert close()
    make_due(database, order_id)
    replies[CLOSE_ORDERS] = {
        "orders": {
            "nodes": [{"id": "gid://shopify/Order/123", "tags": observed["tags"]}],
            "pageInfo": {"hasNextPage": False},
        }
    }
    assert close()
    assert not close()
    assert (
        status()["payment_state"] == "review" and saved()["status"] == "pending_payment"
    )
    assert saved()["cancellation_reason"] is None
    assert calls == [CALCULATE, CREATE, STATE, DELETE, CLOSE_ORDERS, CLOSE_ORDERS]


def test_shopify_payment_requires_the_verified_draft_and_preempts_closure(
    async_checkout,
):
    (
        status,
        cancel,
        send,
        close,
        saved,
        calls,
        replies,
        engine,
        _,
        observed,
        adapter,
        _,
    ) = async_checkout
    assert send()
    assert cancel()["cancellation_pending"]
    reference = observed["tags"][0]
    gid = "gid://shopify/Order/129128"
    with engine.begin() as connection:
        assert local_paid_event(connection, gid, reference) == "deferred"
    assert saved()["status"] == "pending_payment"
    amount = bag("100.80")
    replies[DRAFT_PAYMENT] = {
        "draftOrder": {
            "id": observed["id"],
            "order": {
                "id": gid,
                "displayFinancialStatus": "PAID",
                "cancelledAt": None,
                "currentTotalPriceSet": amount,
                "totalReceivedSet": amount,
                "totalRefundedSet": bag("0"),
            },
        }
    }
    with engine.begin() as connection:
        assert (
            local_paid_event(
                connection,
                gid,
                reference,
                verify=lambda shop, draft, resource: draft_payment(
                    adapter.client, draft, resource
                ),
            )
            == "processed"
        )
    assert saved()["status"] == "paid" and saved()["shopify_order_id"] == gid
    assert not close() and status()["payment_state"] == "paid"
    assert calls == [CALCULATE, CREATE, DRAFT_PAYMENT]
