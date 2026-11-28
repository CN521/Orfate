import base64
import secrets
from io import BytesIO
from uuid import uuid4

import psycopg
import pytest
import test_admin_workspace as staff
import test_checkout as checkout_test
import test_orders as orders_test
import test_pieces as pieces_test
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy import create_engine

from app.core.random_codes import format_code, generate_code
from app.core.reading_crypto import configured_crypto
from app.core.service import ServiceLayer
from app.intake import app as intake_app
from app.intake.routes import NAMES, runtime
from app.shopify.fulfillment import CREATE, LocalFulfillmentTransport
from intake import local

admin_setup = pieces_test.admin_setup
operator = pieces_test.operator
readings = checkout_test.readings
checkout = checkout_test.checkout
local_orders = orders_test.local_orders


def allocate_fixture(db, variant):
    product = db.execute(
        "SELECT product_id FROM variants WHERE id=%s", (variant,)
    ).fetchone()[0]
    batch = db.execute(
        """
        INSERT INTO product_batches(batch_no,product_id,variant_id,quantity,stocked_at)
        VALUES (%s,%s,%s,1,now()) RETURNING id
        """,
        (uuid4().hex, product, variant),
    ).fetchone()[0]
    no = "PACK-" + str(secrets.randbelow(10**14) + 10**14)
    pk = db.execute(
        """
        INSERT INTO pieces(piece_no,product_id,product_batch_id,status)
        VALUES (%s,%s,%s,'allocated') RETURNING id
        """,
        (no, product, batch),
    ).fetchone()[0]
    return no, pk


def intake_photo(admin, service, receipt, number, database, tmp_path, monkeypatch):
    token = checkout_test.ok(
        admin.post("/admin/v1/auth/intake-token", json={"reauthentication": receipt()})
    )["token"]
    engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_intake"),
    )
    service = ServiceLayer.from_database(engine, service.cipher, NAMES)
    monkeypatch.setitem(intake_app.dependency_overrides, runtime, lambda: service)
    monkeypatch.setattr(local, "ROOT", tmp_path)
    data = BytesIO()
    Image.new("RGB", (80, 100), "#a69079").save(data, format="JPEG")
    draft = f"/drafts/{uuid4()}"
    key = str(uuid4())
    try:
        with (
            TestClient(intake_app) as intake,
            TestClient(
                local.app,
                base_url="http://127.0.0.1",
                headers={"Origin": "http://127.0.0.1"},
            ) as desktop,
        ):

            def remote(method, path, token, body=None):
                reply = intake.request(
                    method,
                    "/intake/v1" + path,
                    headers={"Authorization": "Bearer " + token},
                    json=body,
                )
                if not reply.is_success:
                    raise HTTPException(reply.status_code, reply.json()["error"])
                return reply.json()

            monkeypatch.setattr(local, "remote", remote)
            checkout_test.ok(
                desktop.put(
                    draft,
                    json={
                        "kind": "piece_photo",
                        "entries": [{"piece_no": number, "files": [key]}],
                        "images": {key: base64.b64encode(data.getvalue()).decode()},
                    },
                )
            )
            preview = checkout_test.ok(
                desktop.post(draft + "/preview", json={"token": token})
            )
            result = checkout_test.ok(
                desktop.post(
                    draft + "/commit",
                    json={
                        "token": token,
                        "preview_digest": preview["preview_digest"],
                    },
                )
            )
            return result["created"][0]["photo_ids"][0]
    finally:
        engine.dispose()


@pytest.fixture
def fulfillment(local_orders, tmp_path, monkeypatch):
    monkeypatch.setenv("ORFATE_LOCAL_SHIPPING_ENABLED", "true")
    monkeypatch.setenv("ORFATE_STOREFRONT_VERIFY_ENABLED", "true")
    monkeypatch.setenv(
        "ORFATE_LOCAL_PIECE_LOOKUP_KEY",
        base64.b64encode(secrets.token_bytes(32)).decode(),
    )
    monkeypatch.setenv("ORFATE_INTAKE_STAGING_DIR", str(tmp_path / "private"))
    monkeypatch.delenv("ORFATE_INTAKE_MEDIA_BUCKET", raising=False)
    return local_orders


@pytest.mark.parametrize(
    "fault", ["timeout", "tracking_mismatch", "wrong_location", "location_changed"]
)
def test_shopify_dispatch_verifies_mapping_and_recovers_without_duplicate(
    fulfillment, operator, database, tmp_path, monkeypatch, fault
):
    import json

    import httpx

    from app.shopify.client import ShopifyClient
    from app.shopify.fulfillment_dispatch import process_one
    from app.shopify.fulfillment_remote import CREATE as REMOTE_CREATE
    from app.shopify.fulfillment_remote import (
        GROUPS,
        LINES,
        LIST,
        READ,
        ShopifyFulfillmentTransport,
    )

    good = checkout_test.ok
    (call, item, variant), pay, _ = fulfillment
    _, admin, service, _, receipt = operator
    customer = checkout_test.workflow.onboard(call)
    order = orders_test.order_for(call, item, customer=customer)
    payment = uuid4().int % 10**16 + 10**16
    pay(order, payment)
    no = order["order_no"]
    shop = f"shipment-{no[3:].lower()}.myshopify.com"
    location = "gid://shopify/Location/250"
    remote_order = f"gid://shopify/Order/{payment}"
    remote_line = "gid://shopify/LineItem/8001"
    remote_fulfillment = f"gid://shopify/Fulfillment/{payment}"
    group_id = f"gid://shopify/FulfillmentOrder/{payment}"
    group_line = f"gid://shopify/FulfillmentOrderLineItem/{payment}"
    monkeypatch.setenv("ORFATE_SHOPIFY_FULFILLMENT_ENABLED", "true")
    monkeypatch.setenv("ORFATE_SHOPIFY_LOCATION_ID", location)
    monkeypatch.setenv("ORFATE_LOCAL_HOLDINGS_ENABLED", "true")
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            """
            INSERT INTO shopify_checkout_drafts(order_id,shop,state,draft_id)
            SELECT id,%s,'ready',shopify_draft_order_id FROM orders WHERE order_no=%s
        """,
            (shop, no),
        )
        piece_no, piece_id = allocate_fixture(db, variant)
    path = f"/admin/v1/shipping/{no}"
    good(admin.post(path + "/begin", json={}))
    good(admin.post(path + "/pick", json={"piece_no": piece_no}))
    photo = intake_photo(
        admin, service, receipt, piece_no, database, tmp_path, monkeypatch
    )
    card = good(admin.post("/admin/v1/shipping/cards", json={"count": 1}))["cards"][0]
    good(
        admin.post(
            path + "/bind", json={"piece_no": piece_no, "random_code": card["qr"]}
        )
    )
    submission = {"carrier": "UPS", "tracking": "MOCK-UPS-100"}
    queued = good(admin.post(path + "/dispatch", json=submission))
    assert (
        queued["dispatch_state"] == "queued"
        and queued["status"] == "paid"
        and not queued["can_write"]
    )
    assert good(admin.post(path + "/dispatch", json=submission)) == queued
    assert (
        admin.post(
            path + "/dispatch", json=submission | {"tracking": "DIFFERENT"}
        ).status_code
        == 409
    )
    assert (
        call(f"/orders/{no}/cancel", customer=customer, values={}).json()["error"][
            "code"
        ]
        == "order_not_cancellable"
    )

    page = {"hasNextPage": False}
    tracking = [{"company": "UPS", "number": submission["tracking"]}]
    tags = [no, order["group_no"]]
    candidate = {"id": remote_fulfillment, "trackingInfo": tracking}
    visible = False
    calls = []

    def respond(request):
        body = json.loads(request.content)
        query, variables = body["query"], body["variables"]
        calls.append(query)
        if query == GROUPS:
            result = {
                "order": {
                    "id": remote_order,
                    "tags": tags,
                    "cancelledAt": None,
                    "fulfillmentOrders": {
                        "nodes": [
                            {
                                "id": group_id,
                                "status": "OPEN",
                                "assignedLocation": {
                                    "location": {
                                        "id": "gid://shopify/Location/9"
                                        if fault == "wrong_location"
                                        or (
                                            fault == "location_changed"
                                            and calls.count(GROUPS) > 1
                                        )
                                        else location
                                    }
                                },
                                "supportedActions": [{"action": "CREATE_FULFILLMENT"}],
                            }
                        ],
                        "pageInfo": page,
                    },
                }
            }
        elif query == LINES:
            result = {
                "fulfillmentOrder": {
                    "id": group_id,
                    "orderId": remote_order,
                    "lineItems": {
                        "nodes": [
                            {
                                "id": group_line,
                                "totalQuantity": 1,
                                "remainingQuantity": 1,
                                "lineItem": {
                                    "id": remote_line,
                                    "variant": {
                                        "id": "gid://shopify/ProductVariant/"
                                        + item["variant_id"]
                                    },
                                    "customAttributes": [
                                        {"key": "_orfate_unit", "value": "1"}
                                    ],
                                },
                            }
                        ],
                        "pageInfo": page,
                    },
                }
            }
        elif query == REMOTE_CREATE:
            assert variables["input"]["trackingInfo"] == tracking[0]
            assert variables["input"]["lineItemsByFulfillmentOrder"] == [
                {
                    "fulfillmentOrderId": group_id,
                    "fulfillmentOrderLineItems": [{"id": group_line, "quantity": 1}],
                }
            ]
            with psycopg.connect(database, user="postgres") as db:
                assert db.execute(
                    "SELECT state,plan IS NOT NULL FROM shopify_fulfillment_dispatches WHERE shop=%s",
                    (shop,),
                ).fetchone() == ("sending", True)
            if fault == "timeout":
                raise httpx.ReadTimeout("fixture")
            result = {
                "fulfillmentCreate": {
                    "fulfillment": {"id": remote_fulfillment},
                    "userErrors": [],
                }
            }
        elif query == LIST:
            result = {
                "order": {
                    "id": remote_order,
                    "tags": tags,
                    "fulfillments": [candidate] if visible else [],
                }
            }
        else:
            assert query == READ
            result = {
                "fulfillment": candidate
                | {
                    "order": {"id": remote_order},
                    "location": {"id": location},
                    "trackingInfo": [{"company": "UPS", "number": "WRONG"}]
                    if fault == "tracking_mismatch"
                    else tracking,
                    "status": "SUCCESS",
                    "displayStatus": "IN_TRANSIT",
                    "fulfillmentLineItems": {
                        "nodes": [{"lineItem": {"id": remote_line}, "quantity": 1}],
                        "pageInfo": page,
                    },
                }
            }
        return httpx.Response(200, json={"data": result})

    client = ShopifyClient(
        shop, token="fixture", transport=httpx.MockTransport(respond)
    )
    engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_worker"),
    )
    adapter = ShopifyFulfillmentTransport(client)

    def poll():
        return process_one(engine, adapter, shop=shop)

    def due():
        with psycopg.connect(database, user="postgres") as db:
            db.execute(
                "UPDATE shopify_fulfillment_dispatches SET not_before=now() WHERE shop=%s",
                (shop,),
            )

    try:
        assert poll()
        if fault == "timeout":
            assert good(admin.get(path))["dispatch_state"] == "sending"
            due()
            assert poll()
            assert good(admin.get(path))["status"] == "paid"
            visible = True
            due()
            assert poll()
            sent = good(admin.get(path))
            assert (
                sent["dispatch_state"] == "confirmed" and sent["status"] == "in_transit"
            )
            assert sent["fulfillment_id"] == remote_fulfillment
            buyer = good(call(f"/orders/{no}", customer=customer))
            assert buyer["items"][0]["photo_ids"] == [photo]
            with psycopg.connect(database, user="postgres") as db:
                assert db.execute(
                    "SELECT status FROM pieces WHERE id=%s", (piece_id,)
                ).fetchone() == ("sold",)
                assert db.execute(
                    "SELECT shopify_line_id FROM order_items WHERE piece_id=%s",
                    (piece_id,),
                ).fetchone() == (remote_line,)
        else:
            if fault == "tracking_mismatch":
                assert poll()
            review = good(admin.get(path))
            assert review["dispatch_state"] == "review" and review["status"] == "paid"
            assert review["items"][0]["card_bound"] and review["fulfillment_id"] is None
        assert not poll()
        assert calls.count(REMOTE_CREATE) == (
            0 if fault in {"wrong_location", "location_changed"} else 1
        )
    finally:
        engine.dispose()
        client.http.close()


def test_pack_intake_photo_bind_and_dispatch(
    fulfillment, operator, database, tmp_path, monkeypatch
):
    from app.tasks import clear_expired_packing_evidence

    (call, item, variant), pay, _ = fulfillment
    auth, admin, service, actor, receipt = operator
    customer = checkout_test.workflow.onboard(call)
    purchase = orders_test.order_for(call, item, customer=customer)
    pay(purchase, 773401)
    order_no = purchase["order_no"]
    path = f"/admin/v1/shipping/{order_no}"
    packages = "/admin/v1/shipping"
    with psycopg.connect(database, user="postgres") as db:
        product_id = db.execute(
            "SELECT product_id FROM variants WHERE id=%s", (variant,)
        ).fetchone()[0]
        other_variant = db.execute(
            "INSERT INTO variants(sku,product_id,price_minor,currency,available_quantity) VALUES (%s,%s,1200,'USD',1) RETURNING id",
            (uuid4().hex, product_id),
        ).fetchone()[0]
        wrong, _ = allocate_fixture(db, other_variant)
        good, good_id = allocate_fixture(db, variant)
    assert order_no in [
        row["order_no"] for row in checkout_test.ok(admin.get(packages))["orders"]
    ]
    assert "shipping_address" not in checkout_test.ok(admin.get(path))
    assert checkout_test.ok(admin.post(path + "/begin", json={}))["packing_started"]
    dispatch = {
        "tracking": "LOCAL-TRACK-01",
        "carrier": "UPS",
        "evidence_ref": "fixture/video-01",
    }
    assert (
        admin.post(path + "/dispatch", json=dispatch).json()["error"]["code"]
        == "packing_incomplete"
    )
    assert (
        admin.post(path + "/pick", json={"piece_no": wrong}).json()["error"]["code"]
        == "packing_piece_mismatch"
    )
    current = checkout_test.ok(admin.post(path + "/pick", json={"piece_no": good}))
    assert (
        current["items"][0]["piece_no"] == good and not current["items"][0]["photo_ids"]
    )
    assert (
        checkout_test.ok(admin.post(path + "/pick", json={"piece_no": good})) == current
    )
    cards = checkout_test.ok(admin.post(packages + "/cards", json={"count": 2}))[
        "cards"
    ]
    code = cards[0]["code"]
    request = {"piece_no": good, "random_code": cards[0]["qr"]}
    assert (
        admin.post(path + "/bind", json=request).json()["error"]["code"]
        == "packing_photo_required"
    )
    photo_id = intake_photo(
        admin, service, receipt, good, database, tmp_path, monkeypatch
    )
    assert (
        admin.get(f"{path}/photos/{photo_id}").headers["content-type"] == "image/jpeg"
    )
    unissued = {"piece_no": good, "random_code": format_code(generate_code(12))}
    assert (
        admin.post(path + "/bind", json=unissued).json()["error"]["code"]
        == "packing_card_unissued"
    )
    bind = checkout_test.ok(admin.post(path + "/bind", json=request))
    assert bind["items"][0]["card_bound"] and code not in str(bind)
    assert checkout_test.ok(admin.post(path + "/bind", json=request)) == bind
    verification = {"piece_no": good, "random_code": code}
    assert call("/verify", values=verification).status_code == 404
    published = []
    execute = LocalFulfillmentTransport.execute

    def capture(transport, query, variables, shipment_id):
        published.append((query, variables))
        return execute(transport, query, variables, shipment_id)

    monkeypatch.setattr(LocalFulfillmentTransport, "execute", capture)
    sent = checkout_test.ok(admin.post(path + "/dispatch", json=dispatch))
    assert sent["status"] == "shipped" and sent["tracking"] == "LOCAL-TRACK-01"
    assert checkout_test.ok(admin.post(path + "/dispatch", json=dispatch)) == sent
    assert len(published) == 1
    query, variables = published[0]
    assert query == CREATE
    payload = variables["fulfillment"]
    assert payload["trackingInfo"] == {"company": "UPS", "number": "LOCAL-TRACK-01"}
    groups = payload["lineItemsByFulfillmentOrder"]
    assert groups[0]["fulfillmentOrderLineItems"] == [
        {
            "id": f"gid://shopify/FulfillmentOrderLineItem/{current['items'][0]['id']}",
            "quantity": 1,
        }
    ]
    assert (
        admin.post(
            path + "/dispatch", json=dispatch | {"tracking": "CHANGED"}
        ).status_code
        == 409
    )

    buyer_path = f"/orders/{order_no}"
    buyer = checkout_test.ok(call(buyer_path, customer=customer))
    assert buyer["status"] == "shipped" and buyer["items"][0]["photo_ids"] == [photo_id]
    img = call(f"{buyer_path}/photos/{photo_id}", customer=customer)
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    stranger = checkout_test.workflow.onboard(call)
    assert call(f"{buyer_path}/photos/{photo_id}", customer=stranger).status_code == 404
    assert call(f"{buyer_path}/photos/{photo_id}").status_code == 401
    assert checkout_test.ok(call("/verify", values=verification))["piece_photo"]
    assert (
        call(buyer_path + "/cancel", customer=customer, values={}).json()["error"][
            "code"
        ]
        == "order_not_cancellable"
    )
    with auth.connect() as db:
        shipment = db.execute(
            """
            SELECT s.id,s.shopify_fulfillment_id,extract(day FROM s.packing_evidence_expires_at-s.shipped_at) AS days
            FROM shipments s JOIN orders o ON o.id=s.order_id WHERE o.order_no=%s
            """,
            (order_no,),
        ).fetchone()
        assert shipment["shopify_fulfillment_id"].startswith(
            "gid://shopify/Fulfillment/"
        )
        assert shipment["days"] == 120
        attached = db.execute(
            "SELECT shipment_id FROM piece_photos WHERE id=%s", (photo_id,)
        ).fetchone()
        assert attached["shipment_id"] == shipment["id"]
        card = db.execute(
            "SELECT c.code_hash,c.code_enc,p.status FROM piece_cards c JOIN pieces p ON p.current_card_id=c.id WHERE p.id=%s",
            (good_id,),
        ).fetchone()
        assert card["status"] == "sold"
        assert code.encode() not in card["code_enc"]
        assert (
            configured_crypto().decrypt(
                "piece_card",
                "piece_cards",
                "code_enc",
                card["code_hash"].hex(),
                card["code_enc"],
            )
            == code
        )
        assert not db.execute(
            "SELECT 1 FROM shipment_picks WHERE shipment_id=%s", (shipment["id"],)
        ).fetchone()
        assert (
            db.execute(
                "SELECT count(*) AS n FROM operations WHERE type='packing.ship' AND actor_id=%s",
                (actor.record_id,),
            ).fetchone()["n"]
            == 1
        )
        db.execute(
            "UPDATE shipments SET packing_evidence_expires_at=now()-interval '1 second' WHERE id=%s",
            (shipment["id"],),
        )
    clear_expired_packing_evidence.run()
    with auth.connect() as db:
        assert (
            db.execute(
                "SELECT packing_evidence_ref FROM shipments WHERE id=%s",
                (shipment["id"],),
            ).fetchone()["packing_evidence_ref"]
            is None
        )

    viewer, credentials = staff.employee(auth)
    with auth.connect() as db:
        db.execute(
            "INSERT INTO staff_permissions(staff_id,permission_key,effective_at) VALUES (%s,'module.orders:read',now())",
            (viewer,),
        )
    admin.cookies.clear()
    staff.enroll_totp(admin, credentials, auth.clock())
    status = checkout_test.ok(admin.get(path))
    assert (
        not status["can_write"]
        and "email" not in status
        and "shipping_address" not in status
    )
    assert admin.post(packages + "/cards", json={"count": 1}).status_code == 403
    with auth.connect() as db:
        db.execute(
            "INSERT INTO staff_permissions(staff_id,permission_key,effective_at) VALUES (%s,'field.contact',now())",
            (viewer,),
        )
    scoped = checkout_test.ok(admin.get(path))
    assert (
        scoped["email"] == orders_test.EMAIL
        and scoped["shipping_address"]["city"] == "New York"
    )
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT staff_id FROM access_log WHERE action='shipping.contact' AND object_ref=%s",
            (order_no,),
        ).fetchone() == (viewer,)


def test_cancellation_releases_a_picked_piece_and_voids_its_card(
    fulfillment, operator, database, tmp_path, monkeypatch
):
    (call, item, variant), pay, _ = fulfillment
    auth, admin, service, _actor, receipt = operator
    customer = checkout_test.workflow.onboard(call)
    orders = [orders_test.order_for(call, item, customer=customer) for _ in range(2)]
    for i, order in enumerate(orders):
        pay(order, 773402 + i)
    first, second = (f"/admin/v1/shipping/{order['order_no']}" for order in orders)
    with psycopg.connect(database, user="postgres") as db:
        number, piece = allocate_fixture(db, variant)
    for path in (first, second):
        checkout_test.ok(admin.post(path + "/begin", json={}))
    selected = {"piece_no": number}
    checkout_test.ok(admin.post(first + "/pick", json=selected))
    assert (
        admin.post(second + "/pick", json=selected).json()["error"]["code"]
        == "packing_piece_unavailable"
    )
    intake_photo(admin, service, receipt, number, database, tmp_path, monkeypatch)
    card = checkout_test.ok(admin.post("/admin/v1/shipping/cards", json={"count": 1}))[
        "cards"
    ][0]["code"]
    payload = selected | {"random_code": card}
    checkout_test.ok(admin.post(first + "/bind", json=payload))
    cancelled = checkout_test.ok(
        call(f"/orders/{orders[0]['order_no']}/cancel", customer=customer, values={})
    )
    assert cancelled["status"] == "cancelled"
    with auth.connect() as db:
        assert (
            db.execute(
                "SELECT status FROM piece_cards WHERE piece_id=%s", (piece,)
            ).fetchone()["status"]
            == "revoked"
        )
        assert (
            db.execute("SELECT status FROM pieces WHERE id=%s", (piece,)).fetchone()[
                "status"
            ]
            == "allocated"
        )
    checkout_test.ok(admin.post(second + "/pick", json=selected))
    assert (
        admin.post(second + "/bind", json=payload).json()["error"]["code"]
        == "packing_card_used"
    )
