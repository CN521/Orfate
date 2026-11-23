import base64
import hashlib
import secrets
from io import BytesIO
from uuid import uuid4

import psycopg
import pytest
import test_admin_workspace as staff_fixtures
import test_checkout as checkout_test
import test_holdings as fixtures
import test_orders as orders_test
from fastapi.testclient import TestClient
from PIL import Image

from app.admin import app as admin_app
from app.admin.auth import SESSION_COOKIE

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
