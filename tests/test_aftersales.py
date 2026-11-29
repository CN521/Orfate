import base64
import hashlib
import secrets
from io import BytesIO
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import psycopg
import pytest
import test_admin_workspace as staff_fixtures
import test_checkout as checkout_test
import test_holdings as fixtures
import test_orders as orders_test
import test_shipping as shipping_test
from fastapi.testclient import TestClient
from PIL import Image
from psycopg.rows import dict_row

from app.admin import app as admin_app
from app.admin.auth import SESSION_COOKIE
from tools.audit_order_retention import findings

admin_setup = fixtures.admin_setup
operator = fixtures.operator
readings = fixtures.readings
checkout = fixtures.checkout
local_orders = fixtures.local_orders
fulfillment = fixtures.fulfillment
e5 = fixtures.e5
ok = fixtures.ok

API = "/aftersales"
ADMIN = "/admin/v1/aftersales"


@pytest.fixture
def e6(e5, operator, database, monkeypatch):
    monkeypatch.setenv("ORFATE_LOCAL_AFTERSALES_ENABLED", "true")
    ((call, item, variant), pay, _), delivery, _ = e5
    _, admin, *_ = operator
    buyer = checkout_test.workflow.onboard(call)
    order = orders_test.order_for(call, item, customer=buyer)
    pay(order, uuid4().int % 10**16 + 10**16)
    path = "/orders/" + order["order_no"]
    ok(
        call(
            path + "/holding",
            method="PATCH",
            customer=buyer,
            values={"include_when_delivered": True},
        )
    )
    shipment, (piece,) = fixtures.pack(admin, database, variant, order, 1)
    return (
        call,
        admin,
        buyer,
        path,
        shipment,
        delivery,
        piece,
        variant,
        {
            "order_no": order["order_no"],
            "item_id": piece["item_id"],
            "reason": "Private fixture reason",
        },
    )


def picture():
    image = BytesIO()
    Image.new("RGB", (64, 64), "#874939").save(image, format="PNG")
    return {"mime": "image/png", "content": base64.b64encode(image.getvalue()).decode()}


def decision(admin, state, action, **fields):
    return admin.post(
        f"{ADMIN}/{state['aftersale_no']}/decisions",
        json={"version": state["version"], "action": action, **fields},
    )


def inspect(admin, state, repaired=False):
    for step, data in (
        ("approve", {}),
        ("label", {}),
        ("receive", {}),
        ("inspect", {"note": "Checked condition", "repaired": repaired}),
    ):
        state = ok(decision(admin, state, step, **data))
    return state


def test_local_recommendation_purchase_and_return(
    e5, operator, database, tmp_path, monkeypatch
):
    monkeypatch.setenv("ORFATE_STOREFRONT_CATALOG_ENABLED", "true")
    monkeypatch.setenv("ORFATE_LOCAL_AFTERSALES_ENABLED", "true")
    ((call, item, variant), pay, _), delivery, _ = e5
    _, admin, service, _, receipt = operator
    buyer = checkout_test.workflow.onboard(call)
    reading = ok(
        call(
            "/readings", customer=buyer, values={"birth": checkout_test.workflow.BIRTH}
        )
    )
    tiers = reading["reading"]["judgement"]["tiers_display"]
    strongest = next(element for element, tier in tiers.items() if tier == "yong")
    shares = tuple(
        100 if element == strongest else 0
        for element in ("wood", "fire", "earth", "metal", "water")
    )
    code = item["product_code"]
    with psycopg.connect(database, user="postgres") as db:
        product = db.execute(
            "SELECT product_id FROM variants WHERE id=%s", (variant,)
        ).fetchone()[0]
        category = db.execute(
            "INSERT INTO categories(name) VALUES (%s) RETURNING id", (code,)
        ).fetchone()[0]
        composition = db.execute(
            """
            INSERT INTO product_compositions (product_id,wood,fire,earth,metal,water,
                structure,code_version,computed_at)
            VALUES (%s,%s,%s,%s,%s,%s,'{}','fixture',now()) RETURNING id
            """,
            (product, *shares),
        ).fetchone()[0]
        db.execute(
            "UPDATE products SET attributeless=false,composition_id=%s,category_id=%s WHERE id=%s",
            (composition, category, product),
        )
        piece_no, piece_id = shipping_test.allocate_fixture(db, variant)

    listing = ok(
        call("/listing", customer=buyer, mode="self", period="lifetime", category=code)
    )
    assert [product["code"] for product in listing["sections"]["recommended"]] == [code]
    order = orders_test.order_for(call, item, customer=buyer)
    assert order["status"] == "pending_payment"
    order_path = f"/orders/{order['order_no']}"
    payment = uuid4().int % 10**16 + 10**16
    pay(order, payment)
    pay(order, payment)
    assert ok(call(order_path, customer=buyer))["status"] == "paid"
    ok(
        call(
            order_path + "/holding",
            method="PATCH",
            customer=buyer,
            values={"include_when_delivered": True},
        )
    )

    packing = f"/admin/v1/shipping/{order['order_no']}"
    ok(admin.post(packing + "/begin", json={}))
    ok(admin.post(packing + "/pick", json={"piece_no": piece_no}))
    photo = shipping_test.intake_photo(
        admin, service, receipt, piece_no, database, tmp_path, monkeypatch
    )
    card = ok(admin.post("/admin/v1/shipping/cards", json={"count": 1}))["cards"][0]
    verification = {"piece_no": piece_no, "random_code": card["code"]}
    ok(admin.post(packing + "/bind", json=verification))
    shipped = ok(
        admin.post(
            packing + "/dispatch", json={"carrier": "UPS", "tracking": "LOCAL-E2E-01"}
        )
    )
    assert shipped["status"] == "shipped"
    item_id = shipped["items"][0]["id"]
    shipment = shipped["fulfillment_id"]
    delivery(shipment, "in_transit")
    delivery(shipment, "delivered")
    delivery(shipment, "delivered")
    detail = ok(call(order_path, customer=buyer))
    assert detail["status"] == "delivered"
    assert detail["items"][0]["photo_ids"] == [photo]
    assert [
        entry["piece_no"] for entry in ok(call("/holdings", customer=buyer))["items"]
    ] == [piece_no]
    verified = ok(call("/verify", values=verification))
    assert verified["status"] == "already_held"
    ticket = parse_qs(urlsplit(verified["piece_photo"]).query)["ticket"][0]
    assert call("/verify/photo", ticket=ticket).headers["content-type"] == "image/jpeg"

    opened = ok(
        call(
            API,
            customer=buyer,
            values={
                "order_no": order["order_no"],
                "item_id": item_id,
                "type": "return",
                "reason": "Synthetic checkout and return",
            },
        )
    )
    inspected = inspect(admin, opened)
    disposed = ok(decision(admin, inspected, "dispose", disposition="resellable"))
    done = ok(decision(admin, disposed, "complete"))
    assert done["status"] == "complete"
    refund = detail["items"][0]["paid_minor"] + detail["totals"]["tax_minor"]
    assert (
        ok(call(order_path, customer=buyer))["refund_minor"]
        == done["refund_minor"]
        == refund
    )
    assert ok(call("/holdings", customer=buyer))["items"] == []
    assert call("/verify", values=verification).status_code == 404
    assert call("/verify/photo", ticket=ticket).status_code == 404

    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT status,current_card_id FROM pieces WHERE id=%s", (piece_id,)
        ).fetchone() == ("allocated", None)
        assert db.execute(
            "SELECT available_quantity FROM variants WHERE id=%s", (variant,)
        ).fetchone() == (5,)
        assert db.execute(
            "SELECT quantity_delta FROM stock_movements WHERE variant_id=%s ORDER BY id",
            (variant,),
        ).fetchall() == [(-1,), (1,)]
    with psycopg.connect(database, user="role_worker", row_factory=dict_row) as db:
        assert all(row["order_no"] != order["order_no"] for row in findings(db))


@pytest.mark.parametrize("succeeds", [True, False])
def test_shopify_return_waits_for_refund_before_stock_and_card_changes(
    e6, database, monkeypatch, succeeds
):
    from refund_workflow_fixtures import refundable_order

    from app.shopify.refunds import CREATE

    call, admin, buyer, path, shipment, delivery, _, _variant, payload = e6
    delivery(shipment, "delivered")
    monkeypatch.setenv("ORFATE_SHOPIFY_REFUND_WORKER_ENABLED", "true")

    def inventory_state():
        with psycopg.connect(database, user="postgres") as db:
            return db.execute(
                """
                SELECT v.available_quantity,c.status,EXISTS(SELECT 1 FROM holdings h WHERE h.piece_id=p.id AND h.ended_at IS NULL)
                FROM order_items i JOIN variants v ON v.id=i.variant_id JOIN pieces p ON p.id=i.piece_id
                JOIN piece_cards c ON c.piece_id=p.id WHERE i.id=%s ORDER BY c.id DESC LIMIT 1
            """,
                (payload["item_id"],),
            ).fetchone()

    before = inventory_state()
    assert before[1:] == ("active", True)
    with refundable_order(database, payload["order_no"]) as remote:
        case = ok(call(API, customer=buyer, values=payload | {"type": "return"}))
        inspected = inspect(admin, case)
        disposed = ok(decision(admin, inspected, "dispose", disposition="resellable"))
        assert disposed["status"] == "disposed" and inventory_state() == before
        waiting = ok(decision(admin, disposed, "complete"))
        assert waiting["status"] == "refund_pending" and waiting["refund_minor"] == 0
        assert (
            decision(admin, disposed, "complete").json()["error"]["code"]
            == "operation_conflict"
        )
        assert remote.process() and remote.process()
        assert remote.record()["state"] == "pending" and inventory_state() == before
        refund_input = next(
            variables["input"] for query, variables in remote.calls if query == CREATE
        )
        assert refund_input["refundLineItems"] == [
            {
                "lineItemId": remote.line_ids[0],
                "quantity": 1,
                "restockType": "NO_RESTOCK",
            }
        ]
        remote.status = "SUCCESS" if succeeds else "FAILURE"
        remote.due()
        assert remote.process() and not remote.process()
        final = ok(admin.get(f"{ADMIN}/{case['aftersale_no']}"))
        assert final["status"] == ("complete" if succeeds else "refund_review")
        assert inventory_state() == (
            (before[0] + 1, "revoked", False) if succeeds else before
        )
        money = ok(call(path, customer=buyer))["refund_minor"]
        assert (
            final["refund_minor"]
            == money
            == (remote.record()["amount_minor"] if succeeds else 0)
        )
        assert [entry["status"] for entry in final["events"]][-2:] == [
            "refund_pending",
            final["status"],
        ]
        assert [query for query, _ in remote.calls].count(CREATE) == 1


def test_return_refund_private_evidence_and_inventory(
    e6, operator, database, monkeypatch
):
    from app.tasks import purge_expired_aftersale_evidence

    call, admin, buyer, path, shipment, delivery, piece, variant, payload = e6
    delivery(shipment, "delivered")
    order = ok(call(path, customer=buyer))
    assert order["items"][0]["can_request_aftersale"] is True
    amount = order["items"][0]["paid_minor"] + order["totals"]["tax_minor"]
    other = checkout_test.workflow.onboard(call)
    data = payload | {"type": "return", "evidence": [picture()]}
    assert call(API, customer=other, values=data).status_code == 404
    case = ok(call(API, customer=buyer, values=data, key="request-return"))
    ref = case["aftersale_no"]
    assert (
        ok(call(API, customer=buyer, values=data, key="request-return"))["aftersale_no"]
        == ref
    )
    assert (
        call(API, customer=buyer, values=data).json()["error"]["code"]
        == "aftersale_duplicate"
    )
    assert call(API + "/" + ref, customer=other).status_code == 404
    assert ok(call(API, customer=other))["items"] == []
    ticket = case["evidence"][0]["ticket"]
    response = call(API + "/evidence", customer=buyer, ticket=ticket)
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content.startswith(b"\xff\xd8")
    assert response.headers["cache-control"] == "private, no-store"
    assert call(API + "/evidence", customer=other, ticket=ticket).status_code == 404
    staff = ok(admin.get(ADMIN + "/" + ref))
    staff_ticket = staff["evidence"][0]["ticket"]
    assert staff_ticket != ticket
    assert (
        admin.get(ADMIN + "/evidence", params={"ticket": staff_ticket}).content
        == response.content
    )
    assert admin.get(ADMIN + "/evidence", params={"ticket": ticket}).status_code == 404
    with psycopg.connect(database, user="postgres") as db:
        encrypted, body = db.execute(
            """
          SELECT a.reason_enc,e.content FROM aftersales a JOIN aftersale_evidence e ON e.case_id=a.id
          WHERE a.aftersale_no=%s
        """,
            (ref,),
        ).fetchone()
        assert b"Private fixture reason" not in encrypted and not body.startswith(
            b"\xff\xd8"
        )
        db.execute(
            """
          UPDATE aftersale_evidence SET expires_at=now()-interval '1 minute'
          WHERE case_id=(SELECT id FROM aftersales WHERE aftersale_no=%s)
        """,
            (ref,),
        )
    assert call(API + "/evidence", customer=buyer, ticket=ticket).status_code == 404
    purge_expired_aftersale_evidence.run()
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            """
          SELECT count(*) FROM aftersale_evidence e JOIN aftersales a ON a.id=e.case_id WHERE a.aftersale_no=%s
        """,
            (ref,),
        ).fetchone() == (0,)

    assert (
        decision(admin, staff, "receive").json()["error"]["code"]
        == "aftersale_transition_invalid"
    )
    assert (
        decision(admin, staff | {"version": 99}, "approve").json()["error"]["code"]
        == "operation_conflict"
    )
    staff = inspect(admin, staff, repaired=True)
    disposed = ok(decision(admin, staff, "dispose", disposition="repaired_resellable"))
    assert disposed["disposition"] == "repaired_resellable"
    monkeypatch.setenv("ORFATE_LOCAL_AFTERSALE_REFUND_REVIEW_MINOR", "1")
    assert (
        decision(admin, disposed, "complete").json()["error"]["code"]
        == "aftersale_second_review"
    )
    auth, *_ = operator
    staff_id, _ = staff_fixtures.employee(auth)
    token = secrets.token_urlsafe(32)
    with auth.connect() as db:
        db.execute(
            """
            INSERT INTO admin_sessions(token_hash,staff_id,staff_version,authenticated_at,last_seen_at)
            SELECT %s,id,version,%s,%s FROM staff WHERE id=%s
            """,
            (
                hashlib.sha256(token.encode()).digest(),
                auth.clock(),
                auth.clock(),
                staff_id,
            ),
        )
    origin = staff_fixtures.ORIGIN
    with TestClient(admin_app, base_url=origin, headers={"Origin": origin}) as reviewer:
        reviewer.cookies.set(SESSION_COOKIE, token)
        assert reviewer.get(ADMIN + "/" + ref).status_code == 403
        with auth.connect() as db:
            db.execute(
                "INSERT INTO staff_permissions(staff_id,permission_key,effective_at) VALUES (%s,'module.aftersales:write',%s)",
                (staff_id, auth.clock()),
            )
        assert (
            reviewer.get(
                ADMIN + "/evidence", params={"ticket": staff_ticket}
            ).status_code
            == 404
        )
        done = ok(decision(reviewer, disposed, "complete"))
    assert done["refund_minor"] == amount
    assert decision(admin, disposed, "complete").status_code == 409
    timeline = ok(call(API + "/" + ref, customer=buyer))
    assert [entry["status"] for entry in timeline["events"]] == [
        "submitted",
        "approved",
        "awaiting_return",
        "received",
        "inspected",
        "disposed",
        "complete",
    ]
    assert timeline["return_tracking"].startswith("LOCAL-RETURN-")
    assert "inspection" not in timeline
    updated = ok(call(path, customer=buyer))
    assert updated["refund_minor"] == amount
    assert updated["items"][0]["aftersale_no"] == ref
    assert "can_request_aftersale" not in updated["items"][0]
    assert (
        call(f"{path}/items/{piece['item_id']}/card", customer=buyer).status_code == 404
    )
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT status,current_card_id FROM pieces WHERE id=%s",
            (piece["piece_id"],),
        ).fetchone() == ("allocated", None)
        assert db.execute(
            "SELECT available_quantity FROM variants WHERE id=%s", (variant,)
        ).fetchone() == (5,)
        assert db.execute(
            "SELECT count(*) FROM holdings WHERE piece_id=%s AND ended_at IS NULL",
            (piece["piece_id"],),
        ).fetchone() == (0,)
        assert db.execute(
            "SELECT reason,quantity_delta FROM stock_movements WHERE variant_id=%s ORDER BY id",
            (variant,),
        ).fetchall() == [
            ("order_paid", -1),
            ("aftersale_repaired_resellable", 1),
        ]


@pytest.mark.parametrize("photo_count, with_video", [(1, False), (0, True), (2, True)])
def test_aftersale_evidence_at_upload_limits(e6, photo_count, with_video):
    call, _, buyer, _, shipment, delivery, _, _, payload = e6
    delivery(shipment, "delivered")
    evidence = []
    if photo_count:
        image = BytesIO()
        Image.new("RGB", (64, 64), "white").save(image, format="JPEG")
        raw = image.getvalue().ljust(2 * 1024 * 1024, b"\0")
        photo = {"mime": "image/jpeg", "content": base64.b64encode(raw).decode()}
        evidence.extend([photo] * photo_count)

    if with_video:

        def box(kind, content):
            return (len(content) + 8).to_bytes(4, "big") + kind + content

        # Synthetic MP4 boxes exercise upload validation and byte-preserving storage.
        header = box(b"ftyp", b"isom\0\0\0\0") + box(b"moov", b"fixture")
        video = header + box(b"mdat", bytes(12 * 1024 * 1024 - len(header) - 8))
        evidence.append(
            {"mime": "video/mp4", "content": base64.b64encode(video).decode()}
        )

    data = payload | {"type": "return", "evidence": evidence}
    if photo_count == 2:
        too_large = data | {"evidence": [*evidence, picture()]}
        refused = call(API, customer=buyer, values=too_large)
        assert refused.json()["error"]["code"] == "aftersale_evidence_invalid"

    case = ok(call(API, customer=buyer, values=data))
    assert sorted(item["mime"] for item in case["evidence"]) == sorted(
        item["mime"] for item in evidence
    )
    for item in case["evidence"]:
        response = call(API + "/evidence", customer=buyer, ticket=item["ticket"])
        assert response.status_code == 200
        assert response.headers["content-type"] == item["mime"]
        if item["mime"] == "video/mp4":
            assert response.content == video
        else:
            with Image.open(BytesIO(response.content)) as image:
                assert (image.format, image.size) == ("JPEG", (64, 64))


def test_shipping_photo_review_threshold_and_repair_keeps_card(
    e6, database, monkeypatch
):
    call, admin, buyer, path, shipment, delivery, piece, _variant, payload = e6
    monkeypatch.setenv("ORFATE_LOCAL_AFTERSALE_REVIEW_THRESHOLD", "1")
    assert (
        call(API, customer=buyer, values=payload | {"type": "return"}).json()["error"][
            "code"
        ]
        == "aftersale_unavailable"
    )
    broken = payload | {"type": "shipping_issue"}
    assert (
        call(API, customer=buyer, values=broken).json()["error"]["code"]
        == "aftersale_photo_required"
    )
    malformed = broken | {"evidence": [picture() | {"content": "bm90IGEgcGhvdG8="}]}
    assert (
        call(API, customer=buyer, values=malformed).json()["error"]["code"]
        == "aftersale_evidence_invalid"
    )
    first = ok(call(API, customer=buyer, values=broken | {"evidence": [picture()]}))
    first = ok(decision(admin, first, "approve"))
    first = ok(
        decision(
            admin,
            first,
            "resolve_shipping",
            shipping_resolution="resolved",
            note="Carrier confirmed delivery",
        )
    )
    assert first["refund_minor"] == 0 and first["issue_resolution"] == "resolved"
    delivery(shipment, "delivered")
    second = ok(call(API, customer=buyer, values=payload | {"type": "repair"}))
    second = ok(admin.get(ADMIN + "/" + second["aftersale_no"]))
    assert second["review_flag"] and second["customer_cases"] == 2
    second = inspect(admin, second, repaired=True)
    assert (
        decision(admin, second, "dispose", disposition="resellable").status_code == 422
    )
    done = ok(
        decision(admin, second, "complete", carrier="UPS", tracking="REPAIR-DEMO-01")
    )
    assert done["outbound_tracking"] == "REPAIR-DEMO-01" and done["refund_minor"] == 0
    assert (
        ok(call(f"{path}/items/{piece['item_id']}/card", customer=buyer))["random_code"]
        == piece["random_code"]
    )
    assert (
        ok(call("/holdings/home", customer=buyer))["items"][0]["piece_no"]
        == piece["piece_no"]
    )
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT count(*) FROM alerts WHERE type='aftersale_frequency' AND content LIKE %s",
            ("%" + second["aftersale_no"],),
        ).fetchone() == (1,)


def test_exchange_dismantling_and_replacement_dispatch(e6, database):
    call, admin, buyer, _path, shipment, delivery, piece, variant, payload = e6
    delivery(shipment, "delivered")
    with psycopg.connect(database, user="postgres") as db:
        replacement = fixtures.shipping_test.allocate_fixture(db, variant)
        component = db.execute("""
          INSERT INTO components(component_no,name,dimension_refs) VALUES ('E6-RECOVERY','Recovery fixture','{}') RETURNING id
        """).fetchone()[0]
        material = db.execute(
            """
          INSERT INTO materials(component_id,specification,unit) VALUES (%s,'{}','pc') RETURNING id
        """,
            (component,),
        ).fetchone()[0]
        batch = db.execute(
            "INSERT INTO material_batches(material_id,quantity) VALUES (%s,10) RETURNING id",
            (material,),
        ).fetchone()[0]
    assert (
        ok(admin.get(ADMIN + "/materials", params={"q": "E6-RECOVERY"}))["items"][0][
            "id"
        ]
        == batch
    )
    exchange = ok(call(API, customer=buyer, values=payload | {"type": "exchange"}))
    exchange = inspect(admin, exchange)
    assert (
        decision(admin, exchange, "dispose", disposition="dismantle").status_code == 422
    )
    exchange = ok(
        decision(
            admin,
            exchange,
            "dispose",
            disposition="dismantle",
            recovered=[{"batch_id": batch, "quantity": "2"}],
        )
    )
    exchange = ok(decision(admin, exchange, "complete"))
    replacement_order = exchange["replacement_order_no"]
    assert (
        ok(call("/orders/" + replacement_order, customer=buyer))["totals"][
            "total_minor"
        ]
        == 0
    )
    assert (
        decision(admin, exchange, "complete").json()["error"]["code"]
        == "aftersale_replacement_pending"
    )
    fixtures.pack(
        admin,
        database,
        variant,
        {"order_no": replacement_order},
        1,
        existing=replacement,
    )
    done = ok(decision(admin, exchange, "complete"))
    assert done["outbound_tracking"] and done["refund_minor"] == 0
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT status FROM pieces WHERE id=%s", (piece["piece_id"],)
        ).fetchone() == ("retired",)
        assert db.execute(
            "SELECT location,quantity FROM material_stock WHERE batch_id=%s", (batch,)
        ).fetchone() == ("production", 2)
        assert db.execute(
            "SELECT reason,quantity_delta FROM stock_movements WHERE material_batch_id=%s",
            (batch,),
        ).fetchone() == ("aftersale_recovery", 2)
