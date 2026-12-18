from datetime import UTC, datetime
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy import create_engine, text

from app.shopify.client import API_VERSION, ShopifyClient, ShopifyError
from app.shopify.mirror import INVENTORY, handle_event, mirror_inventory, mirror_product
from app.shopify.mutations import mutation
from app.shopify.outbox import enqueue, flush_one
from app.shopify.reconcile import reconcile
from app.shopify.topics import resource
from app.shopify.webhooks import WebhookInbox

SHOP = "shop-name.myshopify.com"


def test_version_cost_and_transient_retries():
    seen, waited = [], []

    def respond(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        if len(seen) == 2:
            return httpx.Response(
                200, json={"errors": [{"extensions": {"code": "THROTTLED"}}]}
            )
        return httpx.Response(200, json={"data": {"shop": {"currencyCode": "USD"}}})

    client = ShopifyClient(
        SHOP,
        token=uuid4().hex,
        transport=httpx.MockTransport(respond),
        sleep=waited.append,
    )
    assert client.execute("{shop{currencyCode}}", {}) == {
        "shop": {"currencyCode": "USD"}
    }
    assert waited == [2.0, 2]
    assert all(r.url.path == f"/admin/api/{API_VERSION}/graphql.json" for r in seen)

    transport = httpx.MockTransport(
        lambda _request: httpx.Response(
            200,
            headers={"X-Shopify-API-Version": "2027-01"},
            json={"data": {}},
        )
    )
    mismatched = ShopifyClient(SHOP, token=uuid4().hex, transport=transport)
    with pytest.raises(ShopifyError, match="shopify_api_version"):
        mismatched.execute("{shop{currencyCode}}", {})


def test_mutation_contracts():
    key = str(uuid4())
    base = {
        "target": "gid://shopify/InventoryItem/31",
        "location": "gid://shopify/Location/12",
    }
    adjust, body, _ = mutation("inventory_adjust", base | {"value": 3}, key)
    assert "@idempotent" in adjust
    assert body["key"] == key and body["input"]["changes"][0]["delta"] == 3
    assert "changeFromQuantity" in body["input"]["changes"][0]
    query, body, _ = mutation(
        "inventory_set", base | {"expected": 12, "value": 15}, key
    )
    assert (
        "compareQuantity" not in query
        and body["input"]["quantities"][0]["changeFromQuantity"] == 12
    )
    with pytest.raises(ValueError):
        mutation("inventory_set", base | {"expected": None, "value": 15}, key)
    _, body, _ = mutation(
        "customer_id",
        {"target": "gid://shopify/Customer/1", "value": "OF-C1"},
        key,
    )
    assert body["metafields"] == [
        {
            "ownerId": "gid://shopify/Customer/1",
            "namespace": "orfate",
            "key": "customer_id",
            "type": "single_line_text_field",
            "value": "OF-C1",
        }
    ]
    with pytest.raises(ValueError):
        mutation(
            "customer_id",
            {
                "target": "gid://shopify/Customer/1",
                "value": "OF-C1",
                "birth": "synthetic",
            },
            key,
        )
    _, body, field = mutation(
        "discount_disable",
        {"target": "gid://shopify/DiscountNode/71", "value": "DiscountCodeBasic"},
        key,
    )
    assert (body, field) == (
        {"id": "gid://shopify/DiscountCodeNode/71"},
        "discountCodeDeactivate",
    )
    assert resource(
        "customers_email_marketing_consent/update", {"customer_id": 13}
    ) == ("gid://shopify/Customer/13")


def test_checkout_inventory_audit_skips_holds_writes_and_resolves_the_same_drift(
    database, monkeypatch
):
    import json

    key = uuid4().hex
    item = f"gid://shopify/InventoryItem/{uuid4().int % 10**16 + 1}"
    location = "gid://shopify/Location/250"
    field = f"checkout_inventory:{location}"
    monkeypatch.setenv("ORFATE_SHOPIFY_LOCATION_ID", location)
    monkeypatch.setenv("ORFATE_SHOPIFY_INVENTORY_AUDIT_ENABLED", "true")
    with psycopg.connect(database, user="postgres") as db:
        product = db.execute(
            "INSERT INTO products(product_code,shopify_product_id,attributeless,published) VALUES (%s,%s,true,true) RETURNING id",
            (key, item.replace("InventoryItem", "Product")),
        ).fetchone()[0]
        variant = db.execute(
            """
            INSERT INTO variants(sku,product_id,inventory_item_id,price_minor,currency,available_quantity)
            VALUES (%s,%s,%s,100,'USD',7) RETURNING id
        """,
            (key, product, item),
        ).fetchone()[0]
        order = db.execute(
            """
            INSERT INTO orders(order_no,group_no,type,status,subtotal_minor,shipping_minor,discount_minor,tax_minor,total_minor,currency,local_checkout)
            VALUES (%s,%s,'normal','pending_payment',100,0,0,0,100,'USD',true) RETURNING id
        """,
            ("OF-" + key.upper(), key),
        ).fetchone()[0]
        db.execute(
            """
            INSERT INTO shopify_checkout_drafts(order_id,shop,state,draft_id)
            VALUES (%s,%s,'ready','gid://shopify/DraftOrder/250')
        """,
            (order, SHOP),
        )
        db.execute(
            """
            INSERT INTO checkout_reservations(order_id,variant_id,quantity,expires_at)
            VALUES (%s,%s,1,now()+interval '1 hour')
        """,
            (order, variant),
        )

    observed = 4
    queries = []

    def respond(request):
        data = json.loads(request.content)
        queries.append(data["query"])
        nodes = (
            []
            if observed is None
            else [
                {
                    "location": {"id": location},
                    "quantities": [{"name": "available", "quantity": observed}],
                }
            ]
        )
        return httpx.Response(
            200,
            json={
                "data": {
                    "inventoryItem": {
                        "id": item,
                        "inventoryLevels": {
                            "nodes": nodes,
                            "pageInfo": {"hasNextPage": False},
                        },
                    }
                }
            },
        )

    client = ShopifyClient(
        SHOP, token="fixture", transport=httpx.MockTransport(respond)
    )
    engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_worker"),
    )

    def mirror():
        with engine.begin() as connection:
            assert mirror_inventory(connection, client, item) == 1

    def drifts():
        with engine.connect() as connection:
            return connection.execute(
                text("""
                SELECT id,status,expected,observed FROM shopify_drift WHERE resource_gid=:item AND field=:field ORDER BY id
            """),
                {"item": item, "field": field},
            ).all()

    try:
        mirror()
        assert drifts() == []
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE orders SET status='cancelled' WHERE id=:id"), {"id": order}
            )
            enqueue(
                connection,
                key,
                [
                    (
                        "inventory_adjust",
                        {"target": item, "location": location, "value": 1},
                    )
                ],
            )
        mirror()
        assert drifts() == []
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE shopify_outbox SET status='written' WHERE batch_key=:key"),
                {"key": key},
            )
        mirror()
        [(drift_id, state, local, remote)] = drifts()
        assert (state, local, remote) == ("open", 7, 4)
        observed = None
        mirror()
        assert drifts() == [(drift_id, "open", 7, {"available": None})]
        observed = 7
        mirror()
        assert drifts() == [(drift_id, "superseded", 7, {"available": None})]
        assert queries == [INVENTORY] * 5
        with psycopg.connect(database, user="postgres") as db:
            assert db.execute(
                """SELECT e.action,e.source FROM trace_events e JOIN trace_event_documents d ON e.id=d.event_id
                WHERE d.document_type='drift' AND d.document_ref=%s ORDER BY e.id""",
                (str(drift_id),),
            ).fetchall() == [
                ("shopify.drift", "unknown"),
                ("shopify.drift.changed", "unknown"),
                ("shopify.drift.superseded", "unknown"),
            ]
        with engine.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT available_quantity FROM variants WHERE id=:id"),
                    {"id": variant},
                )
                == 7
            )
            assert (
                connection.scalar(
                    text(
                        "SELECT count(*) FROM shopify_outbox WHERE payload->>'target'=:item"
                    ),
                    {"item": item},
                )
                == 1
            )
    finally:
        engine.dispose()
        client.http.close()


class FakeShop:
    def __init__(self):
        self.number = uuid4().int % 10**15 + 10
        self.product = f"gid://shopify/Product/{self.number}"
        self.variant = f"gid://shopify/ProductVariant/{self.number}"
        self.item = f"gid://shopify/InventoryItem/{self.number}"
        self.discount = f"gid://shopify/DiscountNode/{self.number}"
        self.location = "gid://shopify/Location/300"
        self.price = "9.00"
        self.state = "ACTIVE"
        self.sku = ""
        self.code = ""
        self.writes = []
        self.fail_once = False
        self.filter = None

    def execute(self, query, variables, *, attempts=5):
        page = {"pageInfo": {"hasNextPage": False}}
        if query.startswith("query ListProducts"):
            self.filter = variables["filter"]
            return {"products": {"nodes": [{"id": self.product}], **page}}
        if query.startswith("query ListCustomers"):
            return {"customers": {"nodes": [], **page}}
        if query.startswith("query ListDiscounts"):
            return {"discountNodes": {"nodes": [{"id": self.discount}], **page}}
        if query.startswith("query DiscountMirror"):
            return {
                "discountNode": {
                    "discount": {"__typename": "DiscountCodeBasic", "status": "ACTIVE"}
                }
            }
        if query.startswith("query InventoryMirror"):
            return {"inventoryItem": None}
        if query.startswith("query ProductMirror"):
            if variables["id"] != self.product:
                return {"product": None}
            return {
                "shop": {"currencyCode": "USD"},
                "product": {
                    "id": self.product,
                    "title": "Synthetic sample",
                    "status": self.state,
                    "updatedAt": "2026-11-22T02:00:00Z",
                    "metafield": {"value": self.code},
                },
            }
        if query.startswith("query VariantMirror"):
            return {
                "product": {
                    "variants": {
                        "nodes": [
                            {
                                "id": self.variant,
                                "price": self.price,
                                "inventoryItem": {"id": self.item, "sku": self.sku},
                            }
                        ],
                        "pageInfo": {"hasNextPage": False},
                    }
                }
            }
        if query.startswith("query MediaMirror"):
            return {
                "product": {"media": {"nodes": [], "pageInfo": {"hasNextPage": False}}}
            }
        assert attempts == 1
        self.writes.append(variables)
        if query.startswith("mutation Status"):
            self.state = variables["product"]["status"]
            return {"productUpdate": {"userErrors": []}}
        if query.startswith("mutation OrfateIdentifier"):
            self.code = variables["metafields"][0]["value"]
            return {"metafieldsSet": {"userErrors": []}}
        if query.startswith("mutation Variant"):
            entry = variables["variants"][0]
            self.sku = entry.get("inventoryItem", {}).get("sku", self.sku)
            self.price = entry.get("price", self.price)
            return {"productVariantsBulkUpdate": {"userErrors": []}}
        if query.startswith("mutation Adjust"):
            if self.fail_once:
                self.fail_once = False
                raise ShopifyError("shopify_transport", retryable=True)
            return {
                "inventoryAdjustQuantities": {
                    "userErrors": [],
                    "inventoryAdjustmentGroup": {
                        "changes": [{"name": "available", "quantityAfterChange": 9}],
                    },
                }
            }
        raise AssertionError(query)


def test_worker_order_stop_fuse_and_drift(database):
    engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_worker"),
    )
    shop = FakeShop()
    inventory = str(uuid4())
    fused = str(uuid4())
    try:
        with engine.begin() as connection:
            mirror_product(connection, shop, shop.product)
            connection.execute(
                text("""
                INSERT INTO settings(setting_key,value,modified_at) VALUES ('emergency_stop','true',now())
                ON CONFLICT(setting_key) DO UPDATE SET value='true'
            """)
            )
            enqueue(
                connection,
                inventory,
                [
                    (
                        "inventory_adjust",
                        {
                            "target": shop.item,
                            "location": shop.location,
                            "value": 2,
                        },
                    )
                ],
            )
        assert not flush_one(engine, shop, shop=SHOP) and not shop.writes
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE settings SET value='false' WHERE setting_key='emergency_stop'"
                )
            )
        for _ in range(3):
            assert flush_one(engine, shop, shop=SHOP)
        assert (shop.state, shop.code, shop.sku) == (
            "DRAFT",
            f"OF-P{shop.number}",
            f"OF-V{shop.number}",
        )
        shop.fail_once = True
        assert not flush_one(engine, shop, shop=SHOP)
        assert not flush_one(engine, shop, shop=SHOP)
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE shopify_outbox SET not_before=now() WHERE batch_key=:key"),
                {"key": inventory},
            )
        assert flush_one(engine, shop, shop=SHOP)
        assert shop.writes[-1]["key"] == shop.writes[-2]["key"]
        with engine.begin() as connection:
            connection.execute(
                text("""
                INSERT INTO settings(setting_key,value,modified_at) VALUES ('shopify.write_fuse','1',now())
            """)
            )
            held = enqueue(
                connection,
                fused,
                [
                    ("product_status", {"target": shop.product, "value": "DRAFT"}),
                    (
                        "product_status",
                        {
                            "target": f"gid://shopify/Product/{shop.number + 1}",
                            "value": "DRAFT",
                        },
                    ),
                ],
            )
        assert held == "held" and not flush_one(engine, shop, shop=SHOP)
        shop.price = "11.00"
        with engine.begin() as connection:
            mirror_product(connection, shop, shop.product)
            mirror_product(connection, shop, shop.product)
            row = connection.execute(
                text("""
                SELECT expected,observed FROM shopify_drift WHERE resource_gid=:id AND status='open'
            """),
                {"id": shop.variant},
            ).one()
        assert row == ("9", "11")
    finally:
        with psycopg.connect(database, user="postgres") as connection:
            connection.execute(
                "DELETE FROM settings WHERE setting_key IN ('emergency_stop','shopify.write_fuse')"
            )
        engine.dispose()


def test_inbox_correlates_distinct_deliveries_of_same_event(database):
    engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_storefront"),
    )
    deliveries, event = [], uuid4().hex
    try:
        inbox = WebhookInbox(engine)
        for _ in range(2):
            inbox.accept(
                uuid4().hex,
                "products/update",
                deliveries.append,
                source_event_id=event,
                resource_gid="gid://shopify/Product/987",
            )
        assert len(deliveries) == 1
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT topic,resource_gid FROM webhook_events WHERE source_event_id=:id"
                ),
                {"id": event},
            ).one()
        assert row == ("products/update", "gid://shopify/Product/987")
    finally:
        engine.dispose()


def test_hourly_recovers_missing_delivery_and_old_delivery_reads_latest(
    database, monkeypatch
):
    engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_worker"),
    )
    shop = FakeShop()
    shop.state = "DRAFT"
    monkeypatch.setattr("app.shopify.mirror.configured_client", lambda: shop)
    instant = datetime(2026, 11, 22, 4, tzinfo=UTC)
    try:
        reconcile(engine, shop, now=instant)
        assert shop.filter == "updated_at:>='2026-11-22T02:00:00+00:00'"
        shop.price = "12"
        reconcile(engine, shop, now=instant)
        with engine.begin() as connection:
            assert (
                connection.scalar(
                    text(
                        "SELECT record_count FROM shopify_sync_runs WHERE run_key='hourly-2026112204'"
                    )
                )
                >= 2
            )
            assert (
                connection.scalar(
                    text(
                        "SELECT payload->>'price' FROM shopify_mirror_variants WHERE shopify_id=:id"
                    ),
                    {"id": shop.variant},
                )
                == "9.00"
            )
            assert (
                handle_event(connection, "products/update", shop.product) == "processed"
            )
            assert (
                handle_event(connection, "products/create", shop.product) == "processed"
            )
            assert (
                connection.scalar(
                    text(
                        "SELECT payload->>'price' FROM shopify_mirror_variants WHERE shopify_id=:id"
                    ),
                    {"id": shop.variant},
                )
                == "12"
            )
        reconcile(engine, shop, full=True, now=instant)
        with engine.connect() as connection:
            assert (
                connection.scalar(
                    text("""
                    SELECT observed->>'status' FROM shopify_drift
                    WHERE resource_gid=:id AND field='discount' AND status='open'
                """),
                    {"id": shop.discount},
                )
                == "ACTIVE"
            )
    finally:
        engine.dispose()
