import base64
import hashlib
import hmac
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
import test_checkout as checkout_test
import test_orders as orders_test
import test_shipping as shipping_test
from fastapi.testclient import TestClient
from PIL import Image

from app.shopify import routes
from app.storefront import app

admin_setup = shipping_test.admin_setup
operator = shipping_test.operator
readings = shipping_test.readings
checkout = shipping_test.checkout
local_orders = shipping_test.local_orders
fulfillment = shipping_test.fulfillment
ok = checkout_test.ok


@pytest.fixture
def e5(fulfillment, monkeypatch):
    from app.tasks import confirm_local_deliveries, shopify_webhook

    monkeypatch.setenv("ORFATE_LOCAL_HOLDINGS_ENABLED", "true")
    monkeypatch.setenv("ORFATE_LOCAL_DELIVERY_FALLBACK_DAYS", "14")

    def send(fulfillment, status):
        key = uuid4().hex
        body = json.dumps(
            {
                "id": int(fulfillment.rsplit("/", 1)[1]),
                "shipment_status": status,
                "email": "fixture-private@example.test",
            }
        ).encode()
        queued = []
        with (
            monkeypatch.context() as settings,
            TestClient(app, raise_server_exceptions=False) as client,
        ):
            settings.setattr(routes, "_publish", queued.append)
            reply = client.post(
                "/webhooks/shopify",
                content=body,
                headers={
                    "X-Shopify-Topic": "fulfillments/update",
                    "X-Shopify-Shop-Domain": checkout_test.workflow.SHOP,
                    "X-Shopify-Webhook-Id": key,
                    "X-Shopify-Hmac-Sha256": base64.b64encode(
                        hmac.digest(orders_test.SECRET, body, "sha256")
                    ).decode(),
                },
            )
            assert reply.status_code == 200 and queued == [key], reply.text
            shopify_webhook.run(key)

    return fulfillment, send, confirm_local_deliveries.run


def stage_photo(db, piece):
    root = Path(os.environ["ORFATE_INTAKE_STAGING_DIR"])
    relative = f"intake/piece-photos/{uuid4()}/{uuid4()}.jpg"
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (80, 100), "#aa9081").save(path)
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    media = db.execute(
        """
        INSERT INTO media_files(type,visibility,record_type,record_id,object_path,checksum)
        VALUES ('piece_photo','private','piece',%s,%s,%s) RETURNING id
        """,
        (piece, relative, checksum),
    ).fetchone()[0]
    return db.execute(
        "INSERT INTO piece_photos(piece_id,file_id,taken_at) VALUES (%s,%s,now()) RETURNING id",
        (piece, media),
    ).fetchone()[0]


def pack(admin, database, variant, order, units, *, existing=None):
    reference = order["order_no"]
    path = f"/admin/v1/shipping/{reference}"
    ok(admin.post(path + "/begin", json={}))
    cards = ok(admin.post("/admin/v1/shipping/cards", json={"count": units}))["cards"]
    pieces = []
    with psycopg.connect(database, user="postgres") as db:
        for card in cards:
            no, piece = existing or shipping_test.allocate_fixture(db, variant)
            pieces.append(
                {
                    "piece_no": no,
                    "piece_id": piece,
                    "photo_id": stage_photo(db, piece),
                    "random_code": card["code"],
                }
            )
    for piece in pieces:
        fields = {key: piece[key] for key in ("piece_no", "random_code")}
        ok(admin.post(path + "/pick", json={"piece_no": fields["piece_no"]}))
        ok(admin.post(path + "/bind", json=fields))
    sent = ok(
        admin.post(
            path + "/dispatch", json={"carrier": "UPS", "tracking": "E5-DEMO-01"}
        )
    )
    for piece, item in zip(pieces, sent["items"], strict=True):
        piece["item_id"] = item["id"]
    return sent["fulfillment_id"], pieces


def test_carrier_autohold_gift_visibility_and_concurrent_claim(e5, operator, database):
    ((call, item, variant), pay, _), send, _ = e5
    _auth, admin, _service, _actor, _receipt = operator
    buyer, first, second = [checkout_test.workflow.onboard(call) for _ in range(3)]
    friend = ok(
        call(
            "/readings",
            customer=buyer,
            values={
                "birth": checkout_test.workflow.BIRTH,
                "subject": "other",
                "authorized": True,
                "name": "Example Friend",
            },
        )
    )["profile_id"]
    ok(call("/cart", customer=buyer, values=item))
    order = orders_test.order_for(call, item | {"profile_id": friend}, customer=buyer)
    pay(order, 778511)
    path = f"/orders/{order['order_no']}"
    ok(
        call(
            path + "/holding",
            method="PATCH",
            customer=buyer,
            values={"include_when_delivered": True},
        )
    )
    shipment, (purchased, gift) = pack(admin, database, variant, order, 2)
    item_path = f"{path}/items/{purchased['item_id']}/card"
    assert call(item_path, customer=buyer).status_code == 404
    assert ok(call("/holdings/gifts", customer=buyer))["items"] == []
    send(shipment, "in_transit")
    assert ok(call(path, customer=buyer))["status"] == "in_transit"
    send(shipment, "delivered")
    send(shipment, "in_transit")
    send(shipment, "delivered")
    detail = ok(call(path, customer=buyer))
    assert detail["status"] == "delivered"
    assert detail["shipments"][0]["delivery_confirmation_method"] == "carrier"
    assert (
        ok(call(item_path, customer=buyer))["random_code"] == purchased["random_code"]
    )
    assert (
        call(f"{path}/items/{gift['item_id']}/card", customer=buyer).status_code == 404
    )
    assert call(item_path, customer=first).status_code == 404
    rows = ok(call("/holdings/home", customer=buyer))
    assert [entry["piece_no"] for entry in rows["items"]] == [purchased["piece_no"]]
    assert rows["gifts"][0]["profile_id"] == friend
    credentials = {key: gift[key] for key in ("piece_no", "random_code")}

    def claim(customer):
        return call("/holdings/claim", values=credentials, customer=customer)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(claim, (first, second)))
    assert sorted(reply.status_code for reply in responses) == [200, 409]
    current, waiting = (
        (first, second) if responses[0].status_code == 200 else (second, first)
    )
    assert claim(waiting).json()["error"]["code"] == "already_held"
    notice = ok(call("/holdings", customer=current))["items"][0]
    assert notice["claim_notice"] is True and notice["source"] == "gift"
    assert (
        "claimant" not in notice
        and first not in str(notice)
        and second not in str(notice)
    )
    photo = f"/holdings/{notice['id']}/photos/{gift['photo_id']}"
    assert call(photo, customer=current).headers["content-type"] == "image/jpeg"
    assert call(photo, customer=waiting).status_code == 404
    ok(
        call(
            f"/holdings/{notice['id']}",
            method="PATCH",
            customer=current,
            values={"giver_note": "Private fixture note"},
        )
    )
    assert (
        ok(call("/holdings", customer=current))["items"][0]["giver_note"]
        == "Private fixture note"
    )
    ok(call(f"/holdings/gifts/{gift['item_id']}", customer=buyer, method="DELETE"))
    assert ok(call("/holdings/gifts", customer=buyer))["items"] == []
    assert ok(call("/holdings", customer=current))["items"][0]["id"] == notice["id"]
    ok(call(f"/holdings/{notice['id']}", customer=current, method="DELETE"))
    assert call(photo, customer=current).status_code == 404
    assert ok(claim(waiting))["status"] == "held"
    ok(call(f"/holdings/{rows['items'][0]['id']}", customer=buyer, method="DELETE"))
    self_codes = {key: purchased[key] for key in ("piece_no", "random_code")}
    ok(call("/holdings/claim", customer=current, values=self_codes))
    transferred = ok(call("/holdings", customer=current))["items"][0]
    assert call(item_path, customer=buyer).status_code == 404
    ok(call(f"/holdings/{transferred['id']}", customer=current, method="DELETE"))
    assert call(item_path, customer=buyer).status_code == 404
    with psycopg.connect(database, user="postgres") as db:
        assert db.execute(
            "SELECT count(*) FROM alerts WHERE type='piece_claim_conflict' AND content LIKE %s",
            ("%" + gift["piece_no"],),
        ).fetchone() == (1,)
        assert db.execute(
            "SELECT count(*) FROM holdings WHERE piece_id=%s AND ended_at IS NULL",
            (gift["piece_id"],),
        ).fetchone() == (1,)
        assert db.execute(
            "SELECT giver_note FROM holdings WHERE id=%s", (notice["id"],)
        ).fetchone() == (None,)


def test_fallback_opt_out_and_card_service_preserve_or_end_ownership(
    e5, operator, database
):
    ((call, item, variant), pay, _), send, fallback = e5
    _auth, admin, _service, _actor, _receipt = operator
    buyer = checkout_test.workflow.onboard(call)
    order = orders_test.order_for(call, item, customer=buyer)
    pay(order, 778512)
    path = f"/orders/{order['order_no']}"
    ok(
        call(
            path + "/holding",
            method="PATCH",
            customer=buyer,
            values={"include_when_delivered": False},
        )
    )
    shipment, [piece] = pack(admin, database, variant, order, 1)
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            "UPDATE shipments SET shipped_at=now()-interval '15 days' WHERE shopify_fulfillment_id=%s",
            (shipment,),
        )
    fallback()
    fallback()
    view = ok(call(path, customer=buyer))
    assert (
        view["status"] == "delivered"
        and view["shipments"][0]["delivery_confirmation_method"] == "fallback"
    )
    assert ok(call("/holdings", customer=buyer))["items"] == []
    item_path = f"{path}/items/{piece['item_id']}"
    ok(call(item_path + "/holding", customer=buyer, values={}))
    send(shipment, "delivered")
    receipt = ok(call(path, customer=buyer))
    assert receipt["shipments"][0]["delivery_confirmation_method"] == "carrier"
    holding = ok(call("/holdings", customer=buyer))["items"][0]
    piece_path = f"/admin/v1/pieces/{piece['piece_id']}"
    action = {"reason": "Verified customer order", "order_no": order["order_no"]}

    def service(operation, **extra):
        version = ok(admin.get(piece_path))["version"]
        return ok(
            admin.post(
                piece_path + "/card-service",
                json=action | {"action": operation, "version": version} | extra,
            )
        )

    assert service("repair")["issued"] is None
    assert (
        ok(call(item_path + "/card", customer=buyer))["random_code"]
        == piece["random_code"]
    )
    replacement = service("reissue")["issued"]["code"]
    assert replacement != piece["random_code"]
    assert ok(call(item_path + "/card", customer=buyer))["random_code"] == replacement
    stale = {"piece_no": piece["piece_no"], "random_code": piece["random_code"]}
    assert call("/verify", values=stale).status_code == 404
    assert ok(call("/holdings", customer=buyer))["items"][0]["id"] == holding["id"]
    assert service("exchange", resellable=True)["issued"] is None
    assert call(item_path + "/card", customer=buyer).status_code == 404
    assert ok(call("/holdings", customer=buyer))["items"] == []
    assert ok(admin.get(piece_path))["status"] == "allocated"
    assert (
        call("/verify", values=stale | {"random_code": replacement}).status_code == 404
    )
    assert call(f"{path}/photos/{piece['photo_id']}", customer=buyer).status_code == 200
    next_buyer = checkout_test.workflow.onboard(call)
    resale = orders_test.order_for(call, item, customer=next_buyer)
    pay(resale, 778513)
    resend, [new] = pack(
        admin,
        database,
        variant,
        resale,
        1,
        existing=(piece["piece_no"], piece["piece_id"]),
    )
    send(resend, "delivered")
    new_path = f"/orders/{resale['order_no']}"
    code = ok(call(f"{new_path}/items/{new['item_id']}/card", customer=next_buyer))
    assert code["random_code"] == new["random_code"] != replacement
    assert (
        call(f"{new_path}/photos/{piece['photo_id']}", customer=next_buyer).status_code
        == 404
    )
    assert (
        call(f"{new_path}/photos/{new['photo_id']}", customer=next_buyer).status_code
        == 200
    )
