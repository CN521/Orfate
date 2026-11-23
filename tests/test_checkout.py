from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from importlib import import_module
from uuid import uuid4

import psycopg
import pytest
import test_reading_workflow as workflow
from psycopg.types.json import Jsonb

readings = workflow.readings
ADDRESS = {
    "label": "Fixture home",
    "recipient": "Fixture Buyer",
    "line1": "717 Fixture Street",
    "city": "New York",
    "state": "NY",
    "postal_code": "10001",
    "country": "US",
}
EMAIL = "fixture-buyer@example.test"
DETAILS = {"email": EMAIL, "address": ADDRESS}


def ok(reply):
    assert reply.status_code == 200, reply.json()
    return reply.json()


@pytest.fixture
def checkout(readings, database, monkeypatch):
    monkeypatch.setenv("ORFATE_STOREFRONT_BAG_ENABLED", "true")
    monkeypatch.setenv("ORFATE_LOCAL_CHECKOUT_ENABLED", "true")
    monkeypatch.setenv("ORFATE_LOCAL_CHECKOUT_SHIPPING_MINOR", "800")
    monkeypatch.setenv("ORFATE_LOCAL_CHECKOUT_TAX_BPS", "500")
    variant = str(uuid4().int)[:18]
    code = "TEST-" + uuid4().hex[:12]
    gid = f"gid://shopify/Product/{variant}"
    with psycopg.connect(database, user="postgres") as db:
        product = db.execute(
            "INSERT INTO products(product_code,shopify_product_id,attributeless,published) VALUES (%s,%s,true,true) RETURNING id",
            (code, gid),
        ).fetchone()[0]
        db.execute(
            "INSERT INTO shopify_mirror_products(shopify_id,payload,fetched_at) VALUES (%s,%s,now())",
            (
                gid,
                Jsonb(
                    {
                        "status": "ACTIVE",
                        "title": "Checkout fixture",
                        "handle": "stone-study",
                    }
                ),
            ),
        )
        local = db.execute(
            """
            INSERT INTO variants(sku,product_id,shopify_variant_id,price_minor,currency,available_quantity)
            VALUES (%s,%s,%s,8800,'USD',5) RETURNING id
            """,
            (code, product, f"gid://shopify/ProductVariant/{variant}"),
        ).fetchone()[0]
    return readings, {"product_code": code, "variant_id": variant}, local


def setup_guest(call, item, quantity=1):
    token = ok(call("/cart/session", method="POST"))["token"]
    ok(call("/cart", cart_token=token, values=item | {"quantity": quantity}))
    return {"cart_token": token}


def test_quote_and_expiring_guest_order_are_idempotent_and_private(
    checkout, database, monkeypatch
):
    call, item, variant = checkout
    actor = setup_guest(call, item, quantity=2)
    quote = ok(call("/checkout/quote", values=DETAILS, key="quote-a", **actor))
    assert quote == ok(call("/checkout/quote", values=DETAILS, key="quote-a", **actor))
    extra = ok(call("/checkout/quote", values=DETAILS, **actor))
    assert quote["totals"] == {
        "subtotal_minor": 17600,
        "shipping_minor": 800,
        "tax_minor": 920,
        "discount_minor": 0,
        "total_minor": 19320,
        "currency": "USD",
    }
    assert quote["items"][0]["quantity"] == 2 and not quote["no_price_slip"]
    with psycopg.connect(database, user="postgres") as db:
        (enc, order) = db.execute(
            "SELECT details_enc,order_id FROM checkout_quotes WHERE id=%s",
            (quote["quote_id"],),
        ).fetchone()
        assert (
            order is None
            and EMAIL.encode() not in enc
            and b"717 Fixture Street" not in enc
        )
        assert (
            db.execute(
                "SELECT 1 FROM checkout_reservations WHERE variant_id=%s", (variant,)
            ).fetchone()
            is None
        )
    submission = {"quote_id": quote["quote_id"], "recipients_confirmed": True}
    denied = call(
        "/checkout", values=submission | {"recipients_confirmed": False}, **actor
    )
    assert denied.json()["error"]["code"] == "recipients_not_confirmed"
    assert (
        call("/checkout", values=submission, **setup_guest(call, item)).status_code
        == 409
    )
    with psycopg.connect(database, user="postgres") as db:
        db.execute("UPDATE variants SET price_minor=9000 WHERE id=%s", (variant,))
    repriced = call("/checkout", values=submission, **actor)
    assert repriced.json()["error"]["code"] == "quote_changed"
    with psycopg.connect(database, user="postgres") as db:
        db.execute("UPDATE variants SET price_minor=8800 WHERE id=%s", (variant,))

    order = ok(call("/checkout", values=submission, key="place-one", **actor))
    assert order["payment_url"].startswith("/pages/payment-preview?")
    assert order == ok(call("/checkout", values=submission, key="place-one", **actor))
    assert order == ok(call("/checkout", values=submission, **actor))
    stale = call(
        "/checkout", values=submission | {"quote_id": extra["quote_id"]}, **actor
    )
    assert stale.json()["error"]["code"] == "quote_changed"
    assert ok(call("/cart", **actor))["items"] == []
    assert ok(call("/checkout/preview", order=order["order_no"], **actor)) == order
    assert (
        call(
            "/checkout/preview", order=order["order_no"], customer=str(uuid4().int)
        ).status_code
        == 404
    )
    with psycopg.connect(database, user="postgres") as db:
        row = db.execute(
            """
            SELECT id,checkout_email_enc,shipping_address_enc,payment_due_at,
                   shopify_draft_order_id,payment_url_enc
            FROM orders WHERE order_no=%s
            """,
            (order["order_no"],),
        ).fetchone()
        assert EMAIL.encode() not in row[1] and b"717 Fixture Street" not in row[2]
        assert row[4].startswith("gid://shopify/DraftOrder/")
        assert order["payment_url"].encode() not in row[5]
        assert db.execute(
            "SELECT count(*) FROM order_items WHERE order_id=%s", (row[0],)
        ).fetchone() == (2,)
        assert db.execute(
            "SELECT quantity FROM checkout_reservations WHERE order_id=%s", (row[0],)
        ).fetchone() == (2,)
        assert db.execute(
            "SELECT available_quantity FROM variants WHERE id=%s", (variant,)
        ).fetchone() == (5,)
    routes = import_module("app.storefront.checkout")
    original = routes.ready

    def after_deadline(request, identity):
        crypto, _ = original(request, identity)
        return crypto, row[3] + timedelta(seconds=1)

    monkeypatch.setattr(routes, "ready", after_deadline)
    assert (
        call("/checkout/preview", order=order["order_no"], **actor).json()["error"][
            "code"
        ]
        == "payment_link_expired"
    )
    assert (
        call("/checkout", values=submission, key="place-one", **actor).json()["error"][
            "code"
        ]
        == "payment_link_expired"
    )


def test_quiet_gift_flag_and_saved_address_stay_scoped(checkout, database, monkeypatch):
    call, item, variant = checkout
    customer = workflow.onboard(call)
    stranger = workflow.onboard(call)
    profile = ok(
        call(
            "/readings",
            customer=customer,
            values={
                "birth": workflow.BIRTH,
                "subject": "other",
                "name": "Fixture Friend",
                "authorized": True,
            },
        )
    )["profile_id"]
    address = ok(
        call(f"/profiles/{profile}/addresses", customer=customer, values=ADDRESS)
    )
    ok(call("/cart", customer=customer, values=item | {"profile_id": profile}))
    ok(call("/cart", customer=stranger, values=item))
    quote_input = {"email": EMAIL, "address_id": address["id"]}
    assert (
        call("/checkout/quote", customer=stranger, values=quote_input).status_code
        == 404
    )
    assert (
        call(
            "/checkout/quote", customer=customer, values=quote_input | {"addons": [{}]}
        ).json()["error"]["code"]
        == "addon_rule_violation"
    )
    quote = ok(call("/checkout/quote", customer=customer, values=quote_input))
    assert quote["no_price_slip"] and quote["items"][0]["recipient"] == "Fixture Friend"
    store = import_module("app.storefront.checkout_store")
    transport = store.LocalDraftTransport
    seen = []

    class CaptureTransport(transport):
        def execute(self, query, variables, *, attempts):
            seen.append(variables["input"])
            return super().execute(query, variables, attempts=attempts)

    monkeypatch.setattr(store, "LocalDraftTransport", CaptureTransport)
    order = ok(
        call(
            "/checkout",
            customer=customer,
            values={"quote_id": quote["quote_id"], "recipients_confirmed": True},
        )
    )
    assert order["no_price_slip"]
    assert seen[0]["reserveInventoryUntil"] == order["payment_due_at"]
    assert "Fixture Friend" not in str(seen[0]) and profile not in str(seen[0])
    assert seen[0]["lineItems"][0]["priceOverride"] == {
        "amount": "88.00",
        "currencyCode": "USD",
    }
    assert (
        seen[0]["purchasingEntity"]["customerId"]
        == f"gid://shopify/Customer/{customer}"
    )
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT is_gift,unit_price_minor FROM order_items WHERE variant_id=%s",
            (variant,),
        ).fetchall() == [(True, 8800)]


def test_concurrent_checkout_cannot_hold_more_stock_than_available(checkout, database):
    call, item, variant = checkout
    actors = [setup_guest(call, item, quantity=3) for _ in range(2)]
    quotes = [ok(call("/checkout/quote", values=DETAILS, **actor)) for actor in actors]

    def place(index):
        return call(
            "/checkout",
            values={
                "quote_id": quotes[index]["quote_id"],
                "recipients_confirmed": True,
            },
            **actors[index],
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(place, range(2)))
    assert sorted(reply.status_code for reply in results) == [200, 409]
    failed = next(reply for reply in results if reply.status_code == 409)
    assert failed.json()["error"]["code"] == "out_of_stock"
    assert len(failed.json()["error"]["details"]["lines"]) == 1
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT sum(quantity) FROM checkout_reservations WHERE variant_id=%s",
            (variant,),
        ).fetchone() == (3,)
        db.execute(
            "UPDATE checkout_reservations SET expires_at=now()-interval '1 second' WHERE variant_id=%s",
            (variant,),
        )
    losing = results.index(failed)
    assert (
        ok(call("/checkout/quote", values=DETAILS, **actors[losing]))["items"][0][
            "quantity"
        ]
        == 3
    )
