import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from sqlalchemy import URL, create_engine
from test_shopify_drafts import TOTALS, bag, calculation, creation, results

from app.core.reading_crypto import local_crypto
from app.shopify import draft_dispatch as dispatch
from app.shopify.client import ShopifyClient
from app.shopify.draft_orders import (
    CALCULATE,
    CREATE,
    LOOKUP,
    READ,
    ShopifyDraftTransport,
)
from app.shopify.drafts import draft_input


def connect(database, user="postgres"):
    return psycopg.connect(database, user=user, row_factory=dict_row, connect_timeout=5)


@pytest.fixture
def pending(database):
    reference = "OF-" + uuid4().hex.upper()
    group = "OFG-" + uuid4().hex.upper()
    shop = f"draft-{uuid4().hex[:12]}.myshopify.com"
    due = (datetime.now(UTC) + timedelta(hours=12)).replace(microsecond=0)
    crypto = local_crypto(b"draft-dispatch-test-key-fixture!")
    payload = draft_input(
        None,
        reference,
        group,
        [
            {
                "shopify_variant_id": "gid://shopify/ProductVariant/2",
                "price_minor": 10000,
            }
        ],
        {
            "email": "dispatch@example.test",
            "address": {
                "recipient": "Fixture Buyer",
                "line1": "717 Fixture Street",
                "line2": "",
                "city": "New York",
                "state": "NY",
                "postal_code": "10001",
                "country": "US",
                "phone": "",
            },
        },
        TOTALS,
        due,
    )
    with connect(database, "role_storefront") as db:
        order = db.execute(
            """
            INSERT INTO orders(order_no,group_no,type,status,subtotal_minor,shipping_minor,
                discount_minor,tax_minor,total_minor,currency,payment_due_at,local_checkout)
            VALUES (%s,%s,'normal','pending_payment',10000,800,0,900,11700,'USD',%s,true) RETURNING id
        """,
            (reference, group, due),
        ).fetchone()["id"]
        with pytest.raises(ValueError, match="requires a new USD pending order"):
            dispatch.enqueue(
                db,
                crypto,
                order,
                payload | {"presentmentCurrencyCode": "CAD"},
                shop=shop,
            )
        assert dispatch.enqueue(db, crypto, order, payload, shop=shop)
        assert not dispatch.enqueue(db, crypto, order, payload, shop=shop)
        with pytest.raises(ValueError, match="already belongs to a shop"):
            dispatch.enqueue(
                db, crypto, order, payload, shop="other-fixture.myshopify.com"
            )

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
    amounts = {
        "totalLineItemsPriceSet": bag("100"),
        "totalShippingPriceSet": bag("8"),
        "totalDiscountsSet": bag("0"),
        "totalTaxSet": bag("9"),
        "totalPriceSet": bag("117"),
    }
    observed = amounts | {
        "id": f"gid://shopify/DraftOrder/{order}",
        "tags": payload["tags"],
        "status": "OPEN",
        "order": None,
        "invoiceUrl": f"https://{shop}/checkouts/fixture",
        "reserveInventoryUntil": due.isoformat(),
    }
    yield database, engine, crypto, order, shop, payload, amounts, observed
    engine.dispose()


def record(pending):
    database, _, _, order, *_ = pending
    with connect(database) as db:
        return db.execute(
            """
            SELECT d.*,o.payment_url_enc,o.shopify_draft_order_id
            FROM shopify_checkout_drafts d JOIN orders o ON o.id=d.order_id WHERE d.order_id=%s
        """,
            (order,),
        ).fetchone()


def due(pending, *, recoveries=None):
    database, _, _, order, *_ = pending
    with connect(database) as db:
        db.execute(
            """
            UPDATE shopify_checkout_drafts SET not_before=clock_timestamp(),recoveries=COALESCE(%s,recoveries)
            WHERE order_id=%s
        """,
            (recoveries, order),
        )


def mocked(pending, **overrides):
    _, _, _, _, shop, _, amounts, observed = pending
    replies = {
        CALCULATE: calculation(amounts),
        CREATE: creation(observed),
        LOOKUP: results([observed]),
        READ: {"draftOrder": observed},
    }
    replies.update(
        {
            {"calculate": CALCULATE, "create": CREATE, "lookup": LOOKUP}[key]: value
            for key, value in overrides.items()
        }
    )
    calls = []

    def respond(request):
        body = json.loads(request.content)
        query = body["query"]
        calls.append(query)
        row = record(pending)
        # Another connection can see the committed dispatch before any Shopify request.
        assert row["state"] == "sending" and row["claimed_at"] and row["claim_token"]
        reply = replies[query]
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(body["variables"])
        return httpx.Response(200, json={"data": reply})

    client = ShopifyClient(
        shop, token="fixture", transport=httpx.MockTransport(respond)
    )
    return ShopifyDraftTransport(client), calls


def process(pending, adapter):
    _, engine, crypto, _, shop, *_ = pending
    return dispatch.process_one(engine, adapter, crypto, shop=shop)


def ready(pending):
    _, _, crypto, _, _, payload, _, observed = pending
    row = record(pending)
    assert row["state"] == "ready" and row["request_enc"] is None
    assert row["draft_id"] == row["shopify_draft_order_id"] == observed["id"]
    assert observed["invoiceUrl"].encode() not in row["payment_url_enc"]
    assert (
        crypto.decrypt(
            "checkout",
            "orders",
            "payment_url_enc",
            payload["tags"][0],
            row["payment_url_enc"],
        )
        == observed["invoiceUrl"]
    )


def test_celery_worker_is_gated_and_publishes_a_validated_link(pending, monkeypatch):
    monkeypatch.setenv(
        "ORFATE_CELERY_BROKER_URL",
        f"redis://127.0.0.1:{os.environ.get('ORFATE_TEST_REDIS_PORT', '1')}/0",
    )
    from app import tasks

    database, engine, crypto, order, shop, payload, _, _ = pending
    queued = record(pending)
    assert b"dispatch@example.test" not in queued["request_enc"]
    assert b"717 Fixture Street" not in queued["request_enc"]
    assert queued["payment_url_enc"] is None
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        connect(database, "role_storefront") as db,
    ):
        db.execute(
            "SELECT request_enc FROM shopify_checkout_drafts WHERE order_id=%s",
            (order,),
        )
    adapter, calls = mocked(pending)
    monkeypatch.setenv("ORFATE_SHOPIFY_SHOP_DOMAIN", shop)
    monkeypatch.setenv("ORFATE_SHOPIFY_ADMIN_TOKEN", "fixture")
    monkeypatch.setenv("ORFATE_WORKER_DATABASE_URL", engine.url.render_as_string())
    monkeypatch.setattr(tasks, "configured_client", lambda: adapter.client)
    monkeypatch.setattr(tasks, "configured_crypto", lambda: crypto)
    monkeypatch.delenv("ORFATE_SHOPIFY_DRAFT_WORKER_ENABLED", raising=False)
    tasks.shopify_checkout_drafts.run()
    assert record(pending)["state"] == "queued" and calls == []
    monkeypatch.setenv("ORFATE_SHOPIFY_DRAFT_WORKER_ENABLED", "true")
    tasks.shopify_checkout_drafts.run()
    tasks.shopify_checkout_drafts.run()
    ready(pending)
    assert calls == [CALCULATE, CREATE]
    with connect(database, "role_storefront") as db:
        assert not dispatch.enqueue(db, crypto, order, payload, shop=shop)


def test_timeout_recovers_after_the_lookup_index_catches_up(pending):
    lookups = [results([]), results([pending[-1]])]
    adapter, calls = mocked(
        pending, create=httpx.ReadTimeout("fixture"), lookup=lambda _: lookups.pop(0)
    )
    assert process(pending, adapter) and record(pending)["state"] == "sending"
    assert not process(pending, adapter)
    due(pending)
    assert (
        process(pending, adapter)
        and record(pending)["last_error"] == "shopify_draft_not_indexed"
    )
    due(pending)
    assert process(pending, adapter)
    ready(pending)
    assert calls == [CALCULATE, CREATE, LOOKUP, LOOKUP, READ]


def test_process_loss_after_remote_create_recovers_with_a_fresh_worker(
    pending, monkeypatch
):
    adapter, calls = mocked(pending)

    publish = dispatch._publish

    def lost(*args):
        publish(*args)
        raise RuntimeError("fixture process lost")

    with monkeypatch.context() as patch:
        patch.setattr(dispatch, "_publish", lost)
        with pytest.raises(RuntimeError, match="fixture process lost"):
            process(pending, adapter)
    assert calls == [CALCULATE, CREATE]
    assert (
        record(pending)["state"] == "sending"
        and record(pending)["payment_url_enc"] is None
    )
    due(pending)
    restarted, recovery_calls = mocked(pending)
    assert process(pending, restarted)
    ready(pending)
    assert recovery_calls == [LOOKUP, READ]


def test_interruption_before_create_never_grants_permission_to_resend(pending):
    database, engine, _, _, shop, payload, *_ = pending
    assert dispatch.claim(engine, shop)[2]
    adapter, calls = mocked(pending, lookup=results([]))
    due(pending, recoveries=dispatch.MAX_RECOVERIES - 1)
    assert process(pending, adapter)
    assert not process(pending, adapter)
    row = record(pending)
    assert row["state"] == "review" and row["request_enc"] is None
    assert row["payment_url_enc"] is None and calls == [LOOKUP]
    with connect(database) as db:
        assert (
            db.execute(
                """
            SELECT count(*) AS n FROM alerts WHERE type='shopify_draft_dispatch_review' AND content LIKE %s
        """,
                (f"%{payload['tags'][0]}%",),
            ).fetchone()["n"]
            == 1
        )


def test_parallel_worker_skips_the_busy_job(pending):
    started, release = Event(), Event()

    def sending(_):
        started.set()
        assert release.wait(8)
        return creation(pending[-1])

    first, first_calls = mocked(pending, create=sending)
    second, second_calls = mocked(pending)
    with ThreadPoolExecutor(max_workers=1) as pool:
        flight = pool.submit(process, pending, first)
        try:
            assert started.wait(8)
            assert not process(pending, second)
        finally:
            release.set()
        assert flight.result(timeout=8)
    ready(pending)
    assert first_calls == [CALCULATE, CREATE] and second_calls == []


def test_unsent_calculation_timeout_can_be_retried(pending):
    adapter, calls = mocked(pending, calculate=httpx.ReadTimeout("fixture"))
    assert process(pending, adapter)
    row = record(pending)
    assert (
        row["state"] == "queued" and row["claimed_at"] is None and calls == [CALCULATE]
    )
    due(pending)
    adapter, calls = mocked(pending)
    assert process(pending, adapter)
    ready(pending)
    assert calls == [CALCULATE, CREATE]


def test_emergency_stop_defers_the_unsent_job(pending):
    database, *_ = pending
    with connect(database) as db:
        previous = db.execute(
            "SELECT value FROM settings WHERE setting_key='emergency_stop'"
        ).fetchone()
        db.execute("""
            INSERT INTO settings(setting_key,value,modified_at) VALUES ('emergency_stop','true',now())
            ON CONFLICT (setting_key) DO UPDATE SET value=EXCLUDED.value
        """)
    try:
        adapter, calls = mocked(pending)
        assert process(pending, adapter)
        assert record(pending)["state"] == "queued" and calls == []
    finally:
        with connect(database) as db:
            if previous is None:
                db.execute("DELETE FROM settings WHERE setting_key='emergency_stop'")
            else:
                db.execute(
                    "UPDATE settings SET value=%s::jsonb WHERE setting_key='emergency_stop'",
                    (json.dumps(previous["value"]),),
                )


def test_order_changed_while_sending_preserves_the_draft_for_review(pending):
    database, _, _, order, *_, observed = pending

    def sending(_):
        with connect(database) as db:
            db.execute("UPDATE orders SET status='cancelled' WHERE id=%s", (order,))
        return creation(observed)

    adapter, calls = mocked(pending, create=sending)
    assert process(pending, adapter)
    row = record(pending)
    assert (
        row["state"] == "review" and row["last_error"] == "shopify_draft_order_changed"
    )
    assert row["draft_id"] == observed["id"] and row["request_enc"] is None
    assert row["payment_url_enc"] is None and row["shopify_draft_order_id"] is None
    assert calls == [CALCULATE, CREATE]
