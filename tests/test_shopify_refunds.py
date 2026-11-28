import copy
import json
import os
from types import SimpleNamespace

import httpx
import psycopg
import pytest
import test_draft_dispatch as drafts
from psycopg.rows import dict_row
from test_shopify_drafts import bag

from app.shopify import refund_dispatch, refund_intents
from app.shopify.client import ShopifyClient
from app.shopify.refunds import (
    CONTEXT,
    CREATE,
    LOOKUP,
    READ,
    ShopifyRefundTransport,
    refund_note,
)

pending = drafts.pending
CAPTURE = "gid://shopify/OrderTransaction/100"
LINE = "gid://shopify/LineItem/22"
GATEWAY = "shopify_payments"


@pytest.fixture
def job(pending):
    database, engine, _, order_id, shop, payload, _, remote_draft = pending
    order_gid = f"gid://shopify/Order/{order_id}"
    refund_gid = f"gid://shopify/Refund/{order_id}"
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            "UPDATE orders SET status='paid',paid_at=now(),shopify_order_id=%s,shopify_draft_order_id=%s WHERE id=%s",
            (order_gid, remote_draft["id"], order_id),
        )
        db.execute(
            "UPDATE shopify_checkout_drafts SET state='ready',request_enc=NULL,draft_id=%s WHERE order_id=%s",
            (remote_draft["id"], order_id),
        )
    with engine.begin() as connection:

        def enqueue(key="aftersale-1", amount=1234):
            return refund_intents.enqueue(
                connection, order_id, key, amount, shop=shop, line_id=LINE
            )

        key = enqueue()
        assert enqueue() == key
        with pytest.raises(ValueError, match="different terms"):
            enqueue(amount=1235)
        with pytest.raises(ValueError, match="Another refund"):
            enqueue(key="different-aftersale")

    capture = {
        "id": CAPTURE,
        "kind": "SALE",
        "status": "SUCCESS",
        "gateway": GATEWAY,
        "amountSet": bag("117"),
        "parentTransaction": None,
    }
    context = {
        "id": order_gid,
        "tags": payload["tags"],
        "refundable": True,
        "totalReceivedSet": bag("117"),
        "totalRefundedSet": bag("0"),
        "refunds": [],
        "transactions": [capture],
        "lineItems": {
            "nodes": [{"id": LINE, "refundableQuantity": 1}],
            "pageInfo": {"hasNextPage": False},
        },
    }
    lookup = {"id": order_gid, "tags": payload["tags"], "refunds": []}
    transaction = {
        "id": "gid://shopify/OrderTransaction/101",
        "kind": "REFUND",
        "status": "PENDING",
        "gateway": GATEWAY,
        "amountSet": bag("12.34"),
        "parentTransaction": {"id": CAPTURE},
    }
    refund = {
        "id": refund_gid,
        "note": refund_note(key),
        "order": {"id": order_gid},
        "totalRefundedSet": bag("12.34"),
        "transactions": {"nodes": [transaction], "pageInfo": {"hasNextPage": False}},
    }
    replies = {
        CONTEXT: {"order": context},
        LOOKUP: {"order": lookup},
        CREATE: {"refundCreate": {"refund": refund, "userErrors": []}},
        READ: {"refund": refund},
    }
    calls = []

    def respond(request):
        data = json.loads(request.content)
        calls.append(data)
        if data["query"] == CREATE:
            saved = record()
            assert saved["state"] == "sending" and saved["started_at"]
            assert data["variables"] == {"input": saved["plan"], "key": str(key)}
        reply = replies[data["query"]]
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(200, json={"data": reply})

    client = ShopifyClient(
        shop, token="fixture", transport=httpx.MockTransport(respond)
    )
    adapter = ShopifyRefundTransport(client)

    def process():
        return refund_dispatch.process_one(engine, adapter, shop=shop)

    def record():
        with psycopg.connect(database, user="postgres", row_factory=dict_row) as db:
            return db.execute(
                """
                SELECT r.*,o.refund_minor,o.refund_reference FROM shopify_refund_requests r
                JOIN orders o ON o.id=r.order_id WHERE r.id=%s
            """,
                (key,),
            ).fetchone()

    def due(*, aged=False):
        with psycopg.connect(database, user="postgres") as db:
            db.execute(
                """
                UPDATE shopify_refund_requests SET not_before=clock_timestamp(),
                  started_at=CASE WHEN %s THEN clock_timestamp()-interval '25 hours' ELSE started_at END
                WHERE id=%s
            """,
                (aged, key),
            )

    def remote_success(*, visible=True):
        refund["transactions"]["nodes"][0]["status"] = "SUCCESS"
        if visible:
            lookup["refunds"] = [{"id": refund_gid, "note": refund_note(key)}]

    yield SimpleNamespace(
        database=database,
        engine=engine,
        order_id=order_id,
        refund_gid=refund_gid,
        key=key,
        shop=shop,
        adapter=adapter,
        calls=calls,
        replies=replies,
        context=context,
        transaction=transaction,
        process=process,
        record=record,
        due=due,
        success=remote_success,
    )
    client.http.close()


def queries(job):
    return [call["query"] for call in job.calls]


def test_refund_task_uses_original_capture_and_waits_for_success(job, monkeypatch):
    monkeypatch.setenv(
        "ORFATE_CELERY_BROKER_URL",
        f"redis://127.0.0.1:{os.environ.get('ORFATE_TEST_REDIS_PORT', '1')}/0",
    )
    from app import tasks

    monkeypatch.setenv("ORFATE_SHOPIFY_SHOP_DOMAIN", job.shop)
    monkeypatch.setenv("ORFATE_SHOPIFY_ADMIN_TOKEN", "fixture")
    monkeypatch.setenv("ORFATE_WORKER_DATABASE_URL", job.engine.url.render_as_string())
    monkeypatch.setattr(tasks, "configured_client", lambda: job.adapter.client)
    monkeypatch.delenv("ORFATE_SHOPIFY_REFUND_WORKER_ENABLED", raising=False)
    tasks.shopify_refunds.run()
    assert job.record()["state"] == "queued" and queries(job) == []
    monkeypatch.setenv("ORFATE_SHOPIFY_REFUND_WORKER_ENABLED", "true")
    tasks.shopify_refunds.run()
    tasks.shopify_refunds.run()
    row = job.record()
    assert row["state"] == "pending" and row["refund_minor"] == 0
    plan = row["plan"]
    assert not plan["allowOverRefunding"] and plan["currency"] == "USD"
    assert plan["refundLineItems"] == [
        {"lineItemId": LINE, "quantity": 1, "restockType": "NO_RESTOCK"}
    ]
    assert plan["transactions"] == [
        {
            "orderId": row["remote_order_id"],
            "kind": "REFUND",
            "gateway": GATEWAY,
            "parentId": CAPTURE,
            "amount": "12.34",
        }
    ]
    job.due()
    job.success()
    tasks.shopify_refunds.run()
    tasks.shopify_refunds.run()
    settled = job.record()
    assert settled["state"] == "succeeded" and settled["refund_minor"] == 1234
    assert settled["refund_reference"] == job.refund_gid
    assert queries(job) == [CONTEXT, LOOKUP, CONTEXT, CREATE, READ]
    with job.engine.begin() as connection:
        assert (
            refund_intents.enqueue(
                connection,
                job.order_id,
                "aftersale-1",
                1234,
                shop=job.shop,
                line_id=LINE,
            )
            == job.key
        )


@pytest.mark.parametrize("already_created", [True, False])
def test_timeout_recovers_or_reuses_the_same_idempotent_body(job, already_created):
    original = copy.deepcopy(job.replies[CREATE])
    job.replies[CREATE] = httpx.ReadTimeout("fixture")
    assert job.process() and job.process()
    assert job.record()["state"] == "sending" and job.record()["refund_minor"] == 0
    job.due()
    job.success(visible=already_created)
    job.replies[CREATE] = original
    original["refundCreate"]["refund"]["transactions"]["nodes"][0]["status"] = "SUCCESS"
    assert job.process() and not job.process()
    assert job.record()["state"] == "succeeded" and job.record()["refund_minor"] == 1234
    writes = [call["variables"] for call in job.calls if call["query"] == CREATE]
    assert len(writes) == (1 if already_created else 2)
    assert all(entry == writes[0] for entry in writes)


@pytest.mark.parametrize("visible", [True, False])
def test_aged_intent_only_reads_and_never_reissues_refund(job, visible):
    job.replies[CREATE] = httpx.ReadTimeout("fixture")
    assert job.process() and job.process()
    job.due(aged=True)
    job.success(visible=visible)
    assert job.process() and not job.process()
    assert queries(job).count(CREATE) == 1
    row = job.record()
    if visible:
        assert row["state"] == "succeeded" and row["refund_minor"] == 1234
    else:
        assert (
            row["state"] == "review"
            and row["last_error"] == "shopify_refund_retry_window_closed"
        )
        assert row["refund_minor"] == 0


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"amountSet": bag("12.35")}, "shopify_refund_transaction_mismatch"),
        (
            {"parentTransaction": {"id": "gid://shopify/OrderTransaction/200"}},
            "shopify_refund_transaction_mismatch",
        ),
        ({"status": "FAILURE"}, "shopify_refund_transaction_failed"),
    ],
)
def test_incorrect_remote_settlement_never_updates_local_money(job, change, code):
    assert job.process() and job.process()
    job.due()
    job.success()
    job.transaction.update(change)
    assert job.process() and not job.process()
    row = job.record()
    assert row["state"] == "review" and row["last_error"] == code
    assert row["refund_minor"] == 0 and queries(job).count(CREATE) == 1
    with psycopg.connect(job.database, user="postgres") as db:
        assert db.execute(
            "SELECT count(*) FROM alerts WHERE type='shopify_refund_review' AND content LIKE %s",
            (f"%{job.key}%",),
        ).fetchone() == (1,)


def test_untracked_remote_refund_blocks_a_new_write(job):
    job.context["totalRefundedSet"] = bag("5")
    assert job.process() and not job.process()
    assert job.record()["last_error"] == "shopify_refund_balance_mismatch"
    assert job.record()["refund_minor"] == 0 and queries(job) == [CONTEXT]


def test_changed_balance_after_timeout_waits_for_the_refund_to_be_visible(job):
    job.replies[CREATE] = httpx.ReadTimeout("fixture")
    assert job.process() and job.process()
    job.context["totalRefundedSet"] = bag("12.34")
    job.due()
    assert job.process()
    assert job.record()["state"] == "sending" and job.record()["refund_minor"] == 0
    assert queries(job).count(CREATE) == 1
    job.due()
    job.success()
    assert job.process() and not job.process()
    assert job.record()["refund_minor"] == 1234 and queries(job).count(CREATE) == 1


def test_lost_local_commit_recovers_confirmed_remote_refund_once(job, monkeypatch):
    assert job.process()
    # Keep the refund invisible until the mutation is sent.
    job.success(visible=False)
    observe = refund_dispatch._observe

    def lose_connection(*args):
        observe(*args)
        raise RuntimeError("fixture process lost after settlement")

    with monkeypatch.context() as patch:
        patch.setattr(refund_dispatch, "_observe", lose_connection)
        with pytest.raises(RuntimeError, match="fixture process lost"):
            job.process()
    assert job.record()["refund_minor"] == 0 and job.record()["state"] == "sending"
    job.success()
    assert job.process() and not job.process()
    assert job.record()["refund_minor"] == 1234 and queries(job).count(CREATE) == 1
