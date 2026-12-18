import json
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace

import httpx
import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from sqlalchemy import URL, create_engine

from app.shopify.client import ShopifyClient
from app.shopify.refund_dispatch import process_one
from app.shopify.refunds import (
    CANCEL,
    CANCELLATION,
    CONTEXT,
    CREATE,
    LINE_PAGE,
    LOOKUP,
    READ,
    ShopifyRefundTransport,
)

PARENT = "gid://shopify/OrderTransaction/123"
GATEWAY = "shopify_payments"


def money(cents):
    return {
        "presentmentMoney": {
            "amount": str(Decimal(cents).scaleb(-2)),
            "currencyCode": "USD",
        }
    }


@contextmanager
def refundable_order(database, order_no):
    shop = f"refund-{order_no[3:].lower()}.myshopify.com"
    with psycopg.connect(database, user="postgres", row_factory=dict_row) as db:
        order = db.execute(
            "SELECT * FROM orders WHERE order_no=%s", (order_no,)
        ).fetchone()
        db.execute(
            """
            INSERT INTO shopify_checkout_drafts(order_id,shop,state,draft_id) VALUES (%s,%s,'ready',%s)
        """,
            (order["id"], shop, order["shopify_draft_order_id"]),
        )
        variants = db.execute(
            """
            SELECT v.shopify_variant_id FROM order_items i JOIN variants v ON v.id=i.variant_id
            WHERE i.order_id=%s ORDER BY i.id
        """,
            (order["id"],),
        ).fetchall()
    line_ids = [
        f"gid://shopify/LineItem/{7000 + unit}" for unit in range(len(variants))
    ]
    lines = [
        {
            "id": line_id,
            "refundableQuantity": 1,
            "variant": {"id": variant["shopify_variant_id"]},
            "customAttributes": [{"key": "_orfate_unit", "value": str(unit)}],
        }
        for unit, (line_id, variant) in enumerate(
            zip(line_ids, variants, strict=True), 1
        )
    ]
    shopify_id = order["shopify_order_id"]
    remote_id = f"gid://shopify/Refund/{order['id']}"
    tags = [order["order_no"], order["group_no"]]
    gross = order["total_minor"]
    methods = [
        {
            "id": PARENT,
            "kind": "SALE",
            "status": "SUCCESS",
            "gateway": GATEWAY,
            "amountSet": money(gross),
            "parentTransaction": None,
        }
    ]
    remote = SimpleNamespace(
        status="PENDING",
        cancelled=False,
        refund=None,
        cancel_timeout=False,
        fulfillment="UNFULFILLED",
        calls=[],
        line_ids=line_ids,
    )

    def respond(request):
        body = json.loads(request.content)
        query, variables = body["query"], body["variables"]
        remote.calls.append((query, variables))
        data = {"id": shopify_id, "tags": tags}
        refund = remote.refund
        successful_amount = 0
        if refund:
            transaction = refund["transactions"]["nodes"][0]
            transaction["status"] = remote.status
            successful_amount = (
                int(
                    Decimal(transaction["amountSet"]["presentmentMoney"]["amount"])
                    * 100
                )
                if remote.status == "SUCCESS"
                else 0
            )
        if query == CONTEXT:
            payload = {
                "order": data
                | {
                    "refundable": True,
                    "totalReceivedSet": money(gross),
                    "totalRefundedSet": money(successful_amount),
                    "refunds": (
                        [{"id": refund["id"], "note": refund["note"]}] if refund else []
                    ),
                    "transactions": methods,
                    "lineItems": {
                        "nodes": [],
                        "pageInfo": {"hasNextPage": True, "endCursor": "first-page"},
                    },
                }
            }
        elif query == LINE_PAGE:
            assert variables == {"id": shopify_id, "after": "first-page"}
            payload = {
                "order": data
                | {"lineItems": {"nodes": lines, "pageInfo": {"hasNextPage": False}}}
            }
        elif query == LOOKUP:
            payload = {
                "order": data
                | {
                    "refunds": (
                        [{"id": refund["id"], "note": refund["note"]}] if refund else []
                    )
                }
            }
        elif query == CREATE:
            assert refund is None
            mutation = variables["input"]
            submitted = mutation["transactions"][0]
            assert submitted["parentId"] == PARENT and submitted["gateway"] == GATEWAY
            amount = int(Decimal(submitted["amount"]) * 100)
            remote.refund = {
                "id": remote_id,
                "note": mutation["note"],
                "order": {"id": shopify_id},
                "totalRefundedSet": money(amount),
                "transactions": {
                    "nodes": [
                        {
                            "id": "gid://shopify/OrderTransaction/124",
                            "gateway": GATEWAY,
                            "kind": "REFUND",
                            "status": remote.status,
                            "amountSet": money(amount),
                            "parentTransaction": {"id": PARENT},
                        }
                    ],
                    "pageInfo": {"hasNextPage": False},
                },
            }
            payload = {"refundCreate": {"refund": remote.refund, "userErrors": []}}
        elif query == READ:
            payload = {"refund": refund}
        elif query == CANCELLATION:
            payload = {
                "order": data
                | {
                    "cancelledAt": "2026-11-29T00:00:00Z" if remote.cancelled else None,
                    "displayFulfillmentStatus": remote.fulfillment,
                    "totalRefundedSet": money(successful_amount),
                }
            }
        else:
            assert query == CANCEL and variables == {"id": shopify_id}
            assert (
                "originalPaymentMethodsRefund: false" in query
                and "restock: false" in query
            )
            if remote.cancel_timeout:
                raise httpx.ReadTimeout("fixture cancellation")
            payload = {
                "orderCancel": {
                    "job": {"id": "gid://shopify/Job/fixture"},
                    "orderCancelUserErrors": [],
                }
            }
        return httpx.Response(200, json={"data": payload})

    client = ShopifyClient(
        shop, token="fixture", transport=httpx.MockTransport(respond)
    )
    adapter = ShopifyRefundTransport(client)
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

    def due():
        with psycopg.connect(database, user="postgres") as db:
            db.execute(
                "UPDATE shopify_refund_requests SET not_before=clock_timestamp() WHERE order_id=%s",
                (order["id"],),
            )

    def record():
        with psycopg.connect(database, user="postgres", row_factory=dict_row) as db:
            return db.execute(
                """
                SELECT r.*,o.status AS order_status,o.paid_cancel_pending,o.refund_minor FROM shopify_refund_requests r
                JOIN orders o ON o.id=r.order_id WHERE r.order_id=%s
            """,
                (order["id"],),
            ).fetchone()

    remote.due = due
    remote.record = record
    remote.process = lambda: process_one(engine, adapter, shop=shop)
    try:
        yield remote
    finally:
        engine.dispose()
        client.http.close()
