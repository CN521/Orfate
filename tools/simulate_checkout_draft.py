"""Exercise draft recovery and payment reconciliation against synthetic Shopify data."""

import argparse
import json
import os
import re
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.shopify.client import ShopifyClient
from app.shopify.draft_orders import CALCULATE, CREATE, LOOKUP, READ, TOTAL_FIELDS
from app.shopify.mirror import LIST
from app.shopify.order_reconciliation import DRAFT_PAYMENT, ORDER_LIST
from app.shopify.reconcile import reconcile
from tools.simulate_order_payment import PREVIEW_SHOP

PREVIEW_DATABASE = "orfate_mobile_test"
AMOUNTS = {
    "subtotal_minor": 8800,
    "shipping_minor": 800,
    "discount_minor": 0,
    "tax_minor": 0,
    "total_minor": 9600,
}


def reconcile_payment(engine, order_no, order, totals):
    from app import tasks

    shopify_order_id = f"gid://shopify/Order/{10**16 + order['id']}"
    draft_id = order["draft_id"]
    queries = []

    def respond(request):
        packet = json.loads(request.content)
        query, variables = packet["query"], packet["variables"]
        queries.append(query)
        if query == DRAFT_PAYMENT:
            assert variables == {"id": draft_id}
            data = {
                "draftOrder": {
                    "id": draft_id,
                    "order": {
                        "id": shopify_order_id,
                        "displayFinancialStatus": "PAID",
                        "cancelledAt": None,
                        "currentTotalPriceSet": totals["totalPriceSet"],
                        "totalReceivedSet": totals["totalPriceSet"],
                        "totalRefundedSet": {
                            "presentmentMoney": {
                                "amount": "0.00",
                                "currencyCode": "USD",
                            }
                        },
                    },
                }
            }
        else:
            nodes = []
            if query == ORDER_LIST:
                kind = "orders"
                assert variables["filter"].endswith(" financial_status:paid")
                nodes = [
                    {"id": shopify_order_id, "tags": [order_no, order["group_no"]]}
                ]
            else:
                assert query in (LIST["products"], LIST["customers"])
                kind = "products" if query == LIST["products"] else "customers"
            data = {kind: {"nodes": nodes, "pageInfo": {"hasNextPage": False}}}
        return httpx.Response(200, json={"data": data})

    client = ShopifyClient(
        PREVIEW_SHOP, token="preview-fixture", transport=httpx.MockTransport(respond)
    )
    with (
        closing(client.http),
        patch.dict(
            os.environ,
            {
                "ORFATE_WORKER_DATABASE_URL": engine.url.render_as_string(
                    hide_password=False
                ),
                "ORFATE_SHOPIFY_ADMIN_TOKEN": "preview-fixture",
                "ORFATE_LOCAL_ORDERS_ENABLED": "true",
                "ORFATE_SHOPIFY_ORDER_RECONCILIATION_ENABLED": "true",
            },
        ),
        patch.object(tasks, "configured_client", return_value=client),
    ):
        now = datetime.now(UTC)
        tasks.shopify_reconcile.run(False)
        reconcile(engine, client, now=now + timedelta(hours=2))
    assert queries == [
        LIST["products"],
        LIST["customers"],
        ORDER_LIST,
        DRAFT_PAYMENT,
        LIST["products"],
        LIST["customers"],
        ORDER_LIST,
    ]
    with engine.connect() as db:
        runs = (
            db.execute(
                text(
                    "SELECT record_count FROM shopify_sync_runs WHERE finished_at IS NOT NULL ORDER BY run_key"
                )
            )
            .scalars()
            .all()
        )
        paid = db.execute(
            text("""
            SELECT status,shopify_order_id,payment_url_enc IS NULL AS link_retired
            FROM orders WHERE id=:id
            """),
            {"id": order["id"]},
        ).one()
    assert runs == [1, 0] and paid == ("paid", shopify_order_id, True)
    print("Paid order recovered on the first scan. The next scan applied no changes.")


def exercise(worker_url, order_no, *, payment=False):
    url = make_url(worker_url)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host != "127.0.0.1"
        or url.username != "role_worker"
        or url.database != PREVIEW_DATABASE
        or url.query
        or os.environ.get("ORFATE_SHOPIFY_SHOP_DOMAIN") != PREVIEW_SHOP
    ):
        raise ValueError(
            "Use the disposable loopback mobile checkout database and preview shop."
        )

    from app import tasks

    engine = create_engine(url)

    def read_order():
        with engine.connect() as db:
            return (
                db.execute(
                    text("""
                    SELECT o.id,o.group_no,o.status AS order_status,d.state,d.draft_id,d.last_error,
                        d.not_before,d.recoveries, o.payment_url_enc IS NOT NULL AS has_payment_url
                    FROM shopify_checkout_drafts d JOIN orders o ON o.id=d.order_id
                    WHERE d.shop=:shop AND o.order_no=:order
                    """),
                    {"shop": PREVIEW_SHOP, "order": order_no},
                )
                .mappings()
                .one()
            )

    try:
        order = read_order()
        with engine.connect() as db:
            drafts = db.scalar(text("SELECT count(*) FROM shopify_checkout_drafts"))
        if (
            drafts != 1
            or order["state"] != ("ready" if payment else "queued")
            or order["order_status"] != "pending_payment"
        ):
            raise ValueError(
                "The preview database must contain one draft at the expected stage."
            )

        totals = {
            field: {
                "presentmentMoney": {
                    "amount": f"{Decimal(AMOUNTS[key]) / 100:.2f}",
                    "currencyCode": "USD",
                }
            }
            for key, field in TOTAL_FIELDS.items()
        }
        if payment:
            reconcile_payment(engine, order_no, order, totals)
            return
        invoice_url = f"https://{PREVIEW_SHOP}/checkouts/worker-preview-{order_no}"
        draft_id = f"gid://shopify/DraftOrder/{order['id']}"
        tags = [order_no, order["group_no"]]
        draft = {}
        queries = []

        def respond(request):
            packet = json.loads(request.content)
            query, variables = packet["query"], packet["variables"]
            queries.append(query)
            if query in (CALCULATE, CREATE):
                payload = variables["input"]
                assert payload["tags"] == tags
                assert [
                    (line["variantId"], line["quantity"])
                    for line in payload["lineItems"]
                ] == [("gid://shopify/ProductVariant/101", 1)]
                assert payload["presentmentCurrencyCode"] == "USD"
                if query == CALCULATE:
                    data = {
                        "draftOrderCalculate": {
                            "calculatedDraftOrder": totals,
                            "userErrors": [],
                        }
                    }
                else:
                    assert not draft
                    draft.update(
                        totals,
                        id=draft_id,
                        tags=tags,
                        status="OPEN",
                        order=None,
                        invoiceUrl=invoice_url,
                        reserveInventoryUntil=payload["reserveInventoryUntil"],
                    )
                    raise httpx.ReadTimeout(
                        "Synthetic Shopify response lost after draft creation",
                        request=request,
                    )
            elif query == LOOKUP:
                assert variables == {"query": f"tag:{order_no}"} and draft
                data = {
                    "draftOrders": {
                        "nodes": [{"id": draft_id, "tags": tags}],
                        "pageInfo": {"hasNextPage": False},
                    }
                }
            else:
                assert query == READ and variables == {"id": draft_id} and draft
                data = {"draftOrder": draft}
            return httpx.Response(200, json={"data": data})

        client = ShopifyClient(
            PREVIEW_SHOP,
            token="preview-fixture",
            transport=httpx.MockTransport(respond),
        )
        settings = {
            "ORFATE_WORKER_DATABASE_URL": worker_url,
            "ORFATE_SHOPIFY_DRAFT_WORKER_ENABLED": "true",
            "ORFATE_SHOPIFY_ADMIN_TOKEN": "preview-fixture",
            "ORFATE_SHOPIFY_INVOICE_HOST": PREVIEW_SHOP,
        }
        with (
            closing(client.http),
            patch.dict(os.environ, settings),
            patch.object(tasks, "configured_client", return_value=client),
        ):
            tasks.shopify_checkout_drafts.run()
            pending = read_order()
            assert (
                pending["state"] == "sending"
                and pending["last_error"] == "shopify_draft_create_unconfirmed"
            )
            assert not pending["has_payment_url"] and queries == [CALCULATE, CREATE]
            tasks.shopify_checkout_drafts.run()
            assert queries == [CALCULATE, CREATE]
            seconds = (pending["not_before"] - datetime.now(UTC)).total_seconds()
            time.sleep(max(0, seconds) + 0.1)
            tasks.shopify_checkout_drafts.run()
            tasks.shopify_checkout_drafts.run()
            ready = read_order()
            assert ready["state"] == "ready" and ready["draft_id"] == draft_id
            assert ready["has_payment_url"] and ready["recoveries"] == 1
            assert ready["order_status"] == "pending_payment"
            assert queries == [CALCULATE, CREATE, LOOKUP, READ]
        print("Draft creation calls: 1. Recovery lookups: 1. Final state: ready.")
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("order_no")
    parser.add_argument("--reconcile-payment", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"OF-[A-F0-9]{32}", args.order_no):
        parser.error("Provide a valid preview order number.")
    exercise(
        os.environ["ORFATE_WORKER_DATABASE_URL"],
        args.order_no,
        payment=args.reconcile_payment,
    )


if __name__ == "__main__":
    main()
