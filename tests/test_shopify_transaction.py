"""Run one order through the real storefront, warehouse and Worker entry points."""

import base64
import hmac
import json
from contextlib import closing
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import psycopg
import test_aftersales as cases
import test_checkout as checkout_test
import test_holdings as holdings_test
import test_orders as orders_test
import test_shipping as shipping_test
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from refund_workflow_fixtures import money

from app.shopify import draft_orders, fulfillment_remote, mirror, refunds, routes
from app.shopify.client import ShopifyClient
from app.shopify.order_reconciliation import (
    DRAFT_PAYMENT,
    ORDER_LIST,
    recover_paid_orders,
)
from app.shopify.webhooks import webhook_inbox
from app.storefront import app
from tools.audit_order_retention import findings

admin_setup = holdings_test.admin_setup
operator = holdings_test.operator
readings = holdings_test.readings
checkout = holdings_test.checkout
local_orders = holdings_test.local_orders
fulfillment = holdings_test.fulfillment
e5 = holdings_test.e5
ok = checkout_test.ok

LOCATION = "gid://shopify/Location/642"
GATEWAY = "shopify_payments"
TOTALS = {
    "totalLineItemsPriceSet": money(17600),
    "totalShippingPriceSet": money(800),
    "totalDiscountsSet": money(0),
    "totalTaxSet": money(920),
    "totalPriceSet": money(19320),
}


def page(nodes):
    return {"nodes": nodes, "pageInfo": {"hasNextPage": False}}


class TransactionShop:
    def __init__(self, variant, buyer):
        serial = uuid4().int % 10**16 + 10**16
        self.number = serial
        self.buyer = buyer
        self.variant = f"gid://shopify/ProductVariant/{variant}"
        self.inventory = f"gid://shopify/InventoryItem/{serial}"
        self.order = f"gid://shopify/Order/{serial}"
        self.draft = f"gid://shopify/DraftOrder/{serial}"
        self.fulfillment = f"gid://shopify/Fulfillment/{serial}"
        self.group = f"gid://shopify/FulfillmentOrder/{serial}"
        self.refund = f"gid://shopify/Refund/{serial}"
        self.capture = f"gid://shopify/OrderTransaction/{serial}"
        self.line_ids = [f"gid://shopify/LineItem/{serial + unit}" for unit in (1, 2)]
        self.fulfillment_line_ids = [
            f"gid://shopify/FulfillmentOrderLineItem/{serial + unit}" for unit in (1, 2)
        ]
        self.tracking = {"company": "UPS", "number": "E2E-TRACK-42"}
        self.available = 5
        self.draft_request = None
        self.paid = False
        self.shipment_created = False
        self.shipment_visible = False
        self.delivery = "FULFILLED"
        self.refund_input = None
        self.refund_key = None
        self.refund_status = "PENDING"
        self.calls = []

    @property
    def order_header(self):
        assert self.draft_request is not None
        return {"id": self.order, "tags": self.draft_request["tags"]}

    @property
    def order_lines(self):
        return [
            {
                "id": line,
                "variant": {"id": self.variant},
                "refundableQuantity": 1,
                "customAttributes": [{"key": "_orfate_unit", "value": str(unit)}],
            }
            for unit, line in enumerate(self.line_ids, 1)
        ]

    def _draft_response(self, query, variables):
        entry = variables["input"]
        assert [line["variantId"] for line in entry["lineItems"]] == [self.variant] * 2
        assert [line["customAttributes"] for line in entry["lineItems"]] == [
            [{"key": "_orfate_unit", "value": "1"}],
            [{"key": "_orfate_unit", "value": "2"}],
        ]
        assert entry["purchasingEntity"] == {
            "customerId": f"gid://shopify/Customer/{self.buyer}"
        }
        if query == draft_orders.CALCULATE:
            return {
                "draftOrderCalculate": {
                    "calculatedDraftOrder": TOTALS,
                    "userErrors": [],
                }
            }
        assert self.draft_request is None
        self.draft_request = entry
        self.available -= 2
        invoice = f"https://{checkout_test.workflow.SHOP}/checkouts/transaction-fixture"
        return {
            "draftOrderCreate": {
                "userErrors": [],
                "draftOrder": TOTALS
                | {
                    "id": self.draft,
                    "tags": entry["tags"],
                    "order": None,
                    "status": "OPEN",
                    "invoiceUrl": invoice,
                    "reserveInventoryUntil": entry["reserveInventoryUntil"],
                },
            }
        }

    def _fulfillment_response(self, query, variables):
        assert self.paid
        if query == fulfillment_remote.GROUPS:
            assert variables["id"] == self.order
            return {
                "order": self.order_header
                | {
                    "cancelledAt": None,
                    "fulfillmentOrders": page(
                        [
                            {
                                "id": self.group,
                                "status": "OPEN",
                                "assignedLocation": {"location": {"id": LOCATION}},
                                "supportedActions": [{"action": "CREATE_FULFILLMENT"}],
                            },
                        ]
                    ),
                }
            }
        if query == fulfillment_remote.LINES:
            assert variables["id"] == self.group
            return {
                "fulfillmentOrder": {
                    "id": self.group,
                    "orderId": self.order,
                    "lineItems": page(
                        [
                            {
                                "id": gid,
                                "lineItem": line,
                                "totalQuantity": 1,
                                "remainingQuantity": 1,
                            }
                            for gid, line in reversed(
                                list(
                                    zip(
                                        self.fulfillment_line_ids,
                                        self.order_lines,
                                        strict=True,
                                    )
                                )
                            )
                        ]
                    ),
                }
            }
        if query == fulfillment_remote.CREATE:
            submitted = variables["input"]
            assert not self.shipment_created
            assert submitted["trackingInfo"] == self.tracking
            assert submitted["lineItemsByFulfillmentOrder"] == [
                {
                    "fulfillmentOrderId": self.group,
                    "fulfillmentOrderLineItems": [
                        {"id": value, "quantity": 1}
                        for value in self.fulfillment_line_ids
                    ],
                }
            ]
            self.shipment_created = True
            raise httpx.ReadTimeout("Fulfillment committed before fixture timeout")
        candidate = {"id": self.fulfillment, "trackingInfo": [self.tracking]}
        if query == fulfillment_remote.LIST:
            assert variables["id"] == self.order
            return {
                "order": self.order_header
                | {"fulfillments": [candidate] if self.shipment_visible else []}
            }
        assert variables["id"] == self.fulfillment and self.shipment_visible
        return {
            "fulfillment": candidate
            | {
                "order": {"id": self.order},
                "location": {"id": LOCATION},
                "status": "SUCCESS",
                "displayStatus": self.delivery,
                "fulfillmentLineItems": page(
                    [
                        {"quantity": 1, "lineItem": {"id": line}}
                        for line in reversed(self.line_ids)
                    ]
                ),
            }
        }

    def _refund_response(self, query, variables):
        assert self.shipment_created
        saved = self.refund_input
        existing = [{"id": self.refund, "note": saved["note"]}] if saved else []
        if query == refunds.CONTEXT:
            assert variables == {"id": self.order, "withLines": True}
            return {
                "order": self.order_header
                | {
                    "refundable": True,
                    "totalReceivedSet": money(19320),
                    "totalRefundedSet": money(0),
                    "refunds": existing,
                    "lineItems": page(list(reversed(self.order_lines))),
                    "transactions": [
                        {
                            "id": self.capture,
                            "kind": "SALE",
                            "status": "SUCCESS",
                            "gateway": GATEWAY,
                            "amountSet": money(19320),
                            "parentTransaction": None,
                        }
                    ],
                }
            }
        if query == refunds.LOOKUP:
            return {"order": self.order_header | {"refunds": existing}}
        if query == refunds.CREATE:
            assert saved is None
            saved = variables["input"]
            self.refund_input = saved
            self.refund_key = variables["key"]
            assert saved["orderId"] == self.order and saved["currency"] == "USD"
            assert saved["note"] == refunds.refund_note(self.refund_key)
            assert saved["refundLineItems"] == [
                {
                    "lineItemId": self.line_ids[0],
                    "quantity": 1,
                    "restockType": "NO_RESTOCK",
                }
            ]
            assert saved["transactions"] == [
                {
                    "orderId": self.order,
                    "kind": "REFUND",
                    "parentId": self.capture,
                    "gateway": GATEWAY,
                    "amount": "92.60",
                }
            ]
        else:
            assert variables["id"] == self.refund and saved is not None
        amount = money(int(Decimal(saved["transactions"][0]["amount"]) * 100))
        reply = {
            "id": self.refund,
            "note": saved["note"],
            "order": {"id": self.order},
            "totalRefundedSet": amount,
            "transactions": page(
                [
                    {
                        "id": f"gid://shopify/OrderTransaction/{self.number + 99}",
                        "kind": "REFUND",
                        "status": self.refund_status,
                        "gateway": GATEWAY,
                        "amountSet": amount,
                        "parentTransaction": {"id": self.capture},
                    }
                ]
            ),
        }
        if query == refunds.CREATE:
            return {"refundCreate": {"refund": reply, "userErrors": []}}
        return {"refund": reply}

    def respond(self, request):
        packet = json.loads(request.content)
        query, variables = packet["query"], packet["variables"]
        self.calls.append(query)
        if query in {draft_orders.CALCULATE, draft_orders.CREATE}:
            result = self._draft_response(query, variables)
        elif query == DRAFT_PAYMENT:
            assert variables == {"id": self.draft} and self.paid
            result = {
                "draftOrder": {
                    "id": self.draft,
                    "order": {
                        "id": self.order,
                        "displayFinancialStatus": "PAID",
                        "cancelledAt": None,
                        "currentTotalPriceSet": money(19320),
                        "totalReceivedSet": money(19320),
                        "totalRefundedSet": money(0),
                    },
                }
            }
        elif query == ORDER_LIST:
            assert self.paid and "financial_status:paid" in variables["filter"]
            result = {"orders": page([self.order_header])}
        elif query in {
            fulfillment_remote.GROUPS,
            fulfillment_remote.LINES,
            fulfillment_remote.CREATE,
            fulfillment_remote.LIST,
            fulfillment_remote.READ,
        }:
            result = self._fulfillment_response(query, variables)
        elif query in {refunds.CONTEXT, refunds.LOOKUP, refunds.CREATE, refunds.READ}:
            result = self._refund_response(query, variables)
        else:
            assert query == mirror.INVENTORY and variables["id"] == self.inventory
            result = {
                "inventoryItem": {
                    "id": self.inventory,
                    "inventoryLevels": page(
                        [
                            {
                                "location": {"id": LOCATION},
                                "quantities": [
                                    {"name": "available", "quantity": self.available}
                                ],
                            },
                        ]
                    ),
                }
            }
        return httpx.Response(200, json={"data": result})


def inventory_webhook(shop, monkeypatch, worker):
    body = json.dumps({"inventory_item_id": shop.number}).encode()
    delivery_id = uuid4().hex
    queued = []
    with monkeypatch.context() as settings, TestClient(app) as client:
        settings.setattr(routes, "_publish", queued.append)
        response = client.post(
            "/webhooks/shopify",
            content=body,
            headers={
                "X-Shopify-Topic": "inventory_levels/update",
                "X-Shopify-Shop-Domain": checkout_test.workflow.SHOP,
                "X-Shopify-Webhook-Id": delivery_id,
                "X-Shopify-Hmac-Sha256": base64.b64encode(
                    hmac.digest(orders_test.SECRET, body, "sha256")
                ).decode(),
            },
        )
        assert response.status_code == 200 and queued == [delivery_id]
        worker.run(delivery_id)


def test_shopify_checkout_to_return_same_order(
    e5, operator, database, tmp_path, monkeypatch
):
    from app import tasks

    ((call, item, variant), pay, _), delivery_webhook, _ = e5
    _, admin, service, _, reauth = operator
    buyer = str(uuid4().int % 10**16 + 10**16)
    ok(
        call(
            "/me",
            method="PATCH",
            customer=buyer,
            values={"display_name": "Fixture", "handle": uuid4().hex[:18]},
        )
    )
    shop = TransactionShop(item["variant_id"], buyer)
    for name in (
        "ORFATE_SHOPIFY_DRAFT_CHECKOUT_ENABLED",
        "ORFATE_SHOPIFY_DRAFT_WORKER_ENABLED",
        "ORFATE_SHOPIFY_ORDER_RECONCILIATION_ENABLED",
        "ORFATE_SHOPIFY_FULFILLMENT_ENABLED",
        "ORFATE_SHOPIFY_REFUND_WORKER_ENABLED",
        "ORFATE_SHOPIFY_INVENTORY_AUDIT_ENABLED",
        "ORFATE_LOCAL_AFTERSALES_ENABLED",
    ):
        monkeypatch.setenv(name, "true")
    monkeypatch.setenv("ORFATE_SHOPIFY_ADMIN_TOKEN", "fixture")
    monkeypatch.setenv("ORFATE_SHOPIFY_LOCATION_ID", LOCATION)
    client = ShopifyClient(
        checkout_test.workflow.SHOP,
        token="fixture",
        transport=httpx.MockTransport(shop.respond),
    )
    with closing(client.http):
        monkeypatch.setattr(tasks, "configured_client", lambda: client)
        monkeypatch.setattr(mirror, "configured_client", lambda: client)
        with psycopg.connect(database, user="postgres") as db:
            db.execute(
                "UPDATE variants SET inventory_item_id=%s WHERE id=%s",
                (shop.inventory, variant),
            )
            pieces = [shipping_test.allocate_fixture(db, variant) for _ in range(2)]
            second_photo = holdings_test.stage_photo(db, pieces[1][1])

        def inventory():
            with psycopg.connect(database, user="postgres") as db:
                return db.execute(
                    "SELECT available_quantity FROM variants WHERE id=%s", (variant,)
                ).fetchone()[0]

        def drift():
            with psycopg.connect(database, user="postgres") as db:
                return db.execute(
                    """
                    SELECT status,expected,observed FROM shopify_drift WHERE resource_gid=%s AND field=%s ORDER BY id
                """,
                    (shop.inventory, "checkout_inventory:" + LOCATION),
                ).fetchall()

        ok(call("/cart", customer=buyer, values=item | {"quantity": 2}))
        quote = ok(
            call("/checkout/quote", customer=buyer, values=checkout_test.DETAILS)
        )
        body = {"quote_id": quote["quote_id"], "recipients_confirmed": True}
        submitted = call(
            "/checkout", customer=buyer, values=body, key="transaction-fixture"
        )
        assert submitted.status_code == 202, submitted.json()
        order = submitted.json()
        assert order["payment_state"] == "preparing" and order["payment_url"] is None
        assert (
            call(
                "/checkout", customer=buyer, values=body, key="transaction-fixture"
            ).json()
            == order
        )
        assert order["totals"] == {
            "subtotal_minor": 17600,
            "shipping_minor": 800,
            "discount_minor": 0,
            "tax_minor": 920,
            "total_minor": 19320,
            "currency": "USD",
        }
        no = order["order_no"]
        order_api = f"/orders/{no}"
        shipping_api = f"/admin/v1/shipping/{no}"

        tasks.shopify_checkout_drafts.run()
        tasks.shopify_checkout_drafts.run()
        ready = ok(
            call("/checkout/payment", customer=buyer, quote_id=quote["quote_id"])
        )
        assert ready["payment_state"] == "ready" and ready["order_no"] == no
        assert ready["payment_url"].endswith("/checkouts/transaction-fixture")
        assert inventory() == 5 and shop.available == 3
        inventory_webhook(shop, monkeypatch, tasks.shopify_webhook)
        assert drift() == []

        shop.paid = True
        engine = webhook_inbox(worker=True).engine
        assert (
            recover_paid_orders(engine, client, "updated_at:>=2026-01-01T00:00:00Z")
            == 1
        )
        pay(order, shop.number)
        pay(order, shop.number)
        assert ok(call(order_api, customer=buyer))["status"] == "paid"
        assert inventory() == shop.available == 3
        inventory_webhook(shop, monkeypatch, tasks.shopify_webhook)
        assert drift() == []
        ok(
            call(
                order_api + "/holding",
                method="PATCH",
                customer=buyer,
                values={"include_when_delivered": True},
            )
        )

        ok(admin.post(shipping_api + "/begin", json={}))
        first_photo = shipping_test.intake_photo(
            admin, service, reauth, pieces[0][0], database, tmp_path, monkeypatch
        )
        cards = ok(admin.post("/admin/v1/shipping/cards", json={"count": 2}))["cards"]
        verification = [
            {"piece_no": piece_no, "random_code": card["code"]}
            for (piece_no, _), card in zip(pieces, cards, strict=True)
        ]
        for credential in verification:
            ok(
                admin.post(
                    shipping_api + "/pick", json={"piece_no": credential["piece_no"]}
                )
            )
            ok(admin.post(shipping_api + "/bind", json=credential))
        package = {"carrier": "UPS", "tracking": shop.tracking["number"]}
        queued = ok(admin.post(shipping_api + "/dispatch", json=package))
        assert queued["dispatch_state"] == "queued" and queued["fulfillment_id"] is None
        assert ok(admin.post(shipping_api + "/dispatch", json=package)) == queued
        tasks.shopify_fulfillments.run()
        assert (
            shop.shipment_created
            and ok(admin.get(shipping_api))["dispatch_state"] == "sending"
        )
        delivery_webhook(shop.fulfillment, "in_transit")
        assert ok(call(order_api, customer=buyer))["status"] == "paid"

        with psycopg.connect(database, user="postgres") as db:
            db.execute(
                "UPDATE shopify_fulfillment_dispatches SET not_before=now() WHERE order_gid=%s",
                (shop.order,),
            )
        tasks.shopify_fulfillments.run()
        assert ok(admin.get(shipping_api))["dispatch_state"] == "sending"
        shop.shipment_visible = True
        shop.delivery = "IN_TRANSIT"
        with psycopg.connect(database, user="postgres") as db:
            db.execute(
                "UPDATE shopify_fulfillment_dispatches SET not_before=now() WHERE order_gid=%s",
                (shop.order,),
            )
        tasks.shopify_fulfillments.run()
        sent = ok(admin.get(shipping_api))
        assert (
            sent["dispatch_state"] == "confirmed"
            and sent["fulfillment_id"] == shop.fulfillment
        )
        assert ok(call(order_api, customer=buyer))["status"] == "in_transit"
        delivery_webhook(shop.fulfillment, "delivered")
        delivery_webhook(shop.fulfillment, "delivered")
        delivered = ok(call(order_api, customer=buyer))
        assert delivered["status"] == "delivered"
        assert [item["photo_ids"] for item in delivered["items"]] == [
            [first_photo],
            [second_photo],
        ]
        assert {
            entry["piece_no"]
            for entry in ok(call("/holdings", customer=buyer))["items"]
        } == {name for name, _ in pieces}
        first_check = ok(call("/verify", values=verification[0]))
        assert first_check["status"] == "already_held"
        ticket = parse_qs(urlsplit(first_check["piece_photo"]).query)["ticket"][0]
        assert (
            call("/verify/photo", ticket=ticket).headers["content-type"] == "image/jpeg"
        )

        case = ok(
            call(
                cases.API,
                customer=buyer,
                values={
                    "order_no": no,
                    "item_id": sent["items"][0]["id"],
                    "type": "return",
                    "reason": "Synthetic single-unit return",
                },
            )
        )
        inspected = cases.inspect(admin, case)
        disposed = ok(
            cases.decision(admin, inspected, "dispose", disposition="resellable")
        )
        pending = ok(cases.decision(admin, disposed, "complete"))
        assert pending["status"] == "refund_pending" and pending["refund_minor"] == 0
        tasks.shopify_refunds.run()
        tasks.shopify_refunds.run()
        assert inventory() == shop.available == 3
        assert ok(call(order_api, customer=buyer))["refund_minor"] == 0
        assert len(ok(call("/holdings", customer=buyer))["items"]) == 2
        shop.refund_status = "SUCCESS"
        with psycopg.connect(database, user="postgres") as db:
            db.execute(
                "UPDATE shopify_refund_requests SET not_before=now() WHERE remote_order_id=%s",
                (shop.order,),
            )
        tasks.shopify_refunds.run()
        tasks.shopify_refunds.run()
        done = ok(admin.get(f"{cases.ADMIN}/{case['aftersale_no']}"))
        assert done["status"] == "complete" and done["refund_minor"] == 9260
        assert ok(call(order_api, customer=buyer))["refund_minor"] == 9260
        assert [
            entry["piece_no"]
            for entry in ok(call("/holdings", customer=buyer))["items"]
        ] == [pieces[1][0]]
        assert call("/verify", values=verification[0]).status_code == 404
        assert call("/verify/photo", ticket=ticket).status_code == 404
        assert ok(call("/verify", values=verification[1]))["status"] == "already_held"

        assert (inventory(), shop.available) == (4, 3)
        inventory_webhook(shop, monkeypatch, tasks.shopify_webhook)
        inventory_webhook(shop, monkeypatch, tasks.shopify_webhook)
        assert drift() == [("open", 4, 3)]
        shop.available = 4  # Simulate a warehouse correction in Shopify.
        inventory_webhook(shop, monkeypatch, tasks.shopify_webhook)
        assert inventory() == shop.available == 4 and drift() == [("superseded", 4, 3)]

        with psycopg.connect(database, user="postgres") as db:
            assert db.execute(
                """
                SELECT i.shopify_line_id,p.status,c.status FROM order_items i JOIN orders o ON o.id=i.order_id
                JOIN pieces p ON p.id=i.piece_id JOIN piece_cards c ON c.piece_id=p.id
                WHERE o.order_no=%s ORDER BY i.id
            """,
                (no,),
            ).fetchall() == [
                (shop.line_ids[0], "allocated", "revoked"),
                (shop.line_ids[1], "held", "active"),
            ]
            assert db.execute(
                "SELECT quantity_delta,reason FROM stock_movements WHERE variant_id=%s ORDER BY id",
                (variant,),
            ).fetchall() == [
                (-2, "order_paid"),
                (1, "aftersale_resellable"),
            ]
            assert db.execute(
                "SELECT count(*) FROM shopify_outbox WHERE payload->>'target'=%s",
                (shop.inventory,),
            ).fetchone() == (0,)
        with psycopg.connect(database, user="role_worker", row_factory=dict_row) as db:
            assert all(row["order_no"] != no for row in findings(db))
        for mutation in (
            draft_orders.CREATE,
            fulfillment_remote.CREATE,
            refunds.CREATE,
        ):
            assert shop.calls.count(mutation) == 1
