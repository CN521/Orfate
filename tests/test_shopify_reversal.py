import hashlib
import os
import secrets
from datetime import timedelta
from uuid import uuid4

import pytest
import test_admin_workspace
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb
from sqlalchemy import create_engine
from test_core_mechanisms import KeyRing, TestMaster

from app.admin import app
from app.admin.auth import SESSION_COOKIE
from app.core.crypto import Envelope
from app.core.service import ServiceLayer, WriteUnit
from app.shopify.client import ShopifyError
from app.shopify.outbox import flush_one, record_inventory_quantity

admin_setup = test_admin_workspace.local_admin
LOCATION = "gid://shopify/Location/421"


class ReversalShop:
    def __init__(self, item):
        self.item = item
        self.price, self.status, self.published, self.quantity = (
            "12",
            "ARCHIVED",
            False,
            5,
        )
        self.adjustments = []
        self.lose_response = False

    def execute(self, query, variables, *, attempts):
        assert attempts == 1
        if query.startswith("query UndoPrice"):
            return {"variant": {"value": self.price}}
        if query.startswith("query UndoStatus"):
            return {"product": {"value": self.status}}
        if query.startswith("query UndoPublication"):
            return {"product": {"value": self.published}}
        if query.startswith("mutation Variant"):
            self.price = variables["variants"][0]["price"]
            if self.lose_response:
                self.lose_response = False
                raise ShopifyError("shopify_transport", retryable=True)
            return {"productVariantsBulkUpdate": {"userErrors": []}}
        if query.startswith("mutation Status"):
            self.status = variables["product"]["status"]
            return {"productUpdate": {"userErrors": []}}
        if query.startswith("mutation Publish"):
            self.published = True
            return {"publishablePublish": {"userErrors": []}}
        if query.startswith("mutation Unpublish"):
            self.published = False
            return {"publishableUnpublish": {"userErrors": []}}
        if query.startswith("mutation Adjust"):
            change = variables["input"]["changes"][0]
            assert change["inventoryItemId"] == self.item
            assert change["changeFromQuantity"] is None
            self.adjustments.append(change["delta"])
            self.quantity += change["delta"]
            return {
                "inventoryAdjustQuantities": {
                    "userErrors": [],
                    "inventoryAdjustmentGroup": {
                        "changes": [
                            {"name": "available", "quantityAfterChange": self.quantity}
                        ],
                    },
                }
            }
        raise AssertionError(query)


@pytest.fixture
def reversal(admin_setup, database, monkeypatch):
    auth, times, client = admin_setup
    port = os.environ.get("ORFATE_TEST_REDIS_PORT")
    if not port:
        pytest.skip("Approval tests require a disposable Redis server")
    monkeypatch.setenv("ORFATE_CELERY_BROKER_URL", f"redis://127.0.0.1:{port}/0")
    monkeypatch.setenv("ORFATE_SHOPIFY_LOCATION_ID", LOCATION)
    monkeypatch.setenv("ORFATE_SHOPIFY_PUBLICATION_ID", "gid://shopify/Publication/520")
    with auth.connect() as connection:
        previous_stop = connection.execute(
            "SELECT value FROM settings WHERE setting_key='emergency_stop'"
        ).fetchone()
    operator, _ = test_admin_workspace.employee(auth)
    reviewer, _ = test_admin_workspace.employee(auth)
    department = "C5-" + uuid4().hex
    with auth.connect() as connection:
        connection.execute(
            "UPDATE staff SET department=%s WHERE id=%s", (department, operator)
        )
        rule = connection.execute(
            """
            INSERT INTO approval_rules(operation_key,conditions,approval_method,cooldown_minutes,priority,status)
            VALUES ('price.update',%s,'none',0,10000,'active') RETURNING id
        """,
            (Jsonb({"departments": [department]}),),
        ).fetchone()["id"]
    tokens = {}
    for staff in (operator, reviewer):
        token = secrets.token_urlsafe(32)
        tokens[staff] = (token, hashlib.sha256(token.encode()).digest())
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO admin_sessions(token_hash,staff_id,staff_version,authenticated_at,last_seen_at)
                SELECT %s,id,version,%s,%s FROM staff WHERE id=%s
            """,
                (tokens[staff][1], times[0], times[0], staff),
            )
    key = uuid4().hex
    gid = int(key[:14], 16)
    item = f"gid://shopify/InventoryItem/{gid}"
    store = ReversalShop(item)
    engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    worker = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_worker"),
    )
    root = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="postgres"),
    )
    master = TestMaster()
    service = ServiceLayer.from_database(
        engine,
        Envelope(master, KeyRing(master)),
        {
            "staff",
            "staff_permissions",
            "settings",
            "approvals",
            "approval_rules",
            "products",
            "variants",
            "product_batches",
            "material_stock",
            "pieces",
            "stock_movements",
            "alerts",
        },
    )
    monkeypatch.setattr(app.state, "admin_service", service, raising=False)
    with auth.connect() as connection:
        connection.execute(
            """
            INSERT INTO staff_permissions(staff_id,permission_key,effective_at)
            VALUES (%s,'module.products:write',now()),(%s,'module.inventory:write',now()),
                   (%s,'module.products:read',now())
        """,
            (operator, operator, reviewer),
        )
        product = connection.execute(
            """
            INSERT INTO products(product_code,shopify_product_id,attributeless,published)
            VALUES (%s,%s,true,false) RETURNING id
        """,
            (key, f"gid://shopify/Product/{gid}"),
        ).fetchone()["id"]
        variant = connection.execute(
            """
            INSERT INTO variants(sku,product_id,shopify_variant_id,inventory_item_id,price_minor,currency,available_quantity)
            VALUES (%s,%s,%s,%s,1200,'USD',5) RETURNING id
        """,
            (key, product, f"gid://shopify/ProductVariant/{gid}", item),
        ).fetchone()["id"]
        batch = connection.execute(
            """
            INSERT INTO product_batches(batch_no,product_id,variant_id,quantity,stocked_at)
            VALUES (%s,%s,%s,5,now()) RETURNING id
        """,
            (key, product, variant),
        ).fetchone()["id"]
    with worker.begin() as connection:
        record_inventory_quantity(
            connection, {"target": item, "location": LOCATION}, store.quantity
        )

    def mutate(route, body, *, staff=operator):
        token, identity = tokens[staff]
        client.cookies.set(SESSION_COOKIE, token)
        proof = secrets.token_urlsafe(32)
        with auth.connect() as connection:
            connection.execute(
                """
                UPDATE admin_sessions SET reauth_hash=%s,reauth_until=%s WHERE token_hash=%s
            """,
                (
                    hashlib.sha256(proof.encode()).digest(),
                    times[0] + timedelta(minutes=5),
                    identity,
                ),
            )
        return client.post(
            "/admin/v1" + route,
            json=body | {"reason": "Synthetic C5 rollback", "reauthentication": proof},
        )

    def log(batch_key):
        with auth.connect() as connection:
            return connection.execute(
                """
                SELECT operation_no FROM operation_effective WHERE external_impacts @> %s
            """,
                (Jsonb([{"batch_key": batch_key}]),),
            ).fetchone()["operation_no"]

    def flush():
        return flush_one(worker, store, shop="shop-name.myshopify.com")

    def stop(value):
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO settings(setting_key,value,modified_at) VALUES ('emergency_stop',%s,now())
                ON CONFLICT(setting_key) DO UPDATE SET value=excluded.value
            """,
                (Jsonb(value),),
            )

    try:
        stop(False)
        client.cookies.set(SESSION_COOKIE, tokens[operator][0])
        yield (
            auth,
            client,
            mutate,
            log,
            flush,
            stop,
            tokens,
            (operator, reviewer),
            (product, variant, batch),
            store,
        )
    finally:
        from sqlalchemy import text

        with root.begin() as connection:
            connection.execute(
                text("UPDATE approvals SET rule_id=NULL WHERE rule_id=:id"),
                {"id": rule},
            )
            connection.execute(
                text("DELETE FROM approval_rules WHERE id=:id"), {"id": rule}
            )
            if previous_stop is None:
                connection.execute(
                    text("DELETE FROM settings WHERE setting_key='emergency_stop'")
                )
            else:
                connection.execute(
                    text(
                        "UPDATE settings SET value=CAST(:value AS jsonb) WHERE setting_key='emergency_stop'"
                    ),
                    {"value": "true" if previous_stop["value"] else "false"},
                )
        with auth.connect() as connection:
            connection.execute(
                """
                UPDATE shopify_outbox SET status='skipped' WHERE status='pending'
                  AND payload->>'target'=ANY(%s)
            """,
                (
                    [
                        item,
                        f"gid://shopify/ProductVariant/{gid}",
                        f"gid://shopify/Product/{gid}",
                    ],
                ),
            )
        engine.dispose()
        worker.dispose()
        root.dispose()


def test_written_price_can_be_undone_by_module_editor_under_emergency_stop(
    reversal, database
):
    (
        auth,
        client,
        mutate,
        log,
        flush,
        stop,
        tokens,
        (_, reviewer),
        (_, variant, _),
        shop,
    ) = reversal
    amended = mutate(
        "/products/prices",
        {
            "changes": [{"variant_id": variant, "version": 1, "price_minor": 1500}],
            "confirm_missing_cost": True,
        },
    )
    assert amended.status_code == 200, amended.json()
    approval_id = amended.json()["approval_id"]
    batch = f"catalog-approval-{approval_id}"
    route = f"/operations/{log(batch)}"
    original = client.get("/admin/v1" + route).json()
    assert not original["reversible"] and "尚未全部成功" in original["undo_blocked"]
    assert flush() and shop.price == "12"  # Capture the before value durably.
    shop.lose_response = True
    assert not flush() and shop.price == "15"
    with auth.connect() as connection:
        connection.execute(
            "UPDATE shopify_outbox SET not_before=now() WHERE batch_key=%s", (batch,)
        )
    assert flush() and shop.price == "15"
    client.cookies.set(SESSION_COOKIE, tokens[reviewer][0])
    assert client.get("/admin/v1" + route).status_code == 404
    with auth.connect() as connection:
        connection.execute(
            """
            INSERT INTO staff_permissions(staff_id,permission_key,effective_at) VALUES (%s,'module.products:write',now())
        """,
            (reviewer,),
        )
    preview = client.get("/admin/v1" + route).json()
    assert preview["reversible"] and preview["shopify_reversal"][0]["value"] == "12"
    assert all(change["table_name"] != "approvals" for change in preview["changes"])
    with auth.connect() as connection:
        original_row = connection.execute(
            "SELECT * FROM operations WHERE operation_no=%s",
            (route.rsplit("/", 1)[-1],),
        ).fetchone()
    stop(True)
    done = mutate(route + "/undo", {}, staff=reviewer)
    assert done.json() == {"undone": True, "sync_status": "pending"}, done.json()
    with auth.connect() as connection:
        assert (
            connection.execute(
                "SELECT * FROM operations WHERE operation_no=%s",
                (route.rsplit("/", 1)[-1],),
            ).fetchone()
            == original_row
        )
        row = connection.execute(
            "SELECT o.status,o.version,o.external_impacts,e.status AS effective_status,e.version AS effective_version,e.external_impacts AS effective_impacts FROM operations o JOIN operation_effective e USING(operation_no) WHERE o.operation_no=%s",
            (route.rsplit("/", 1)[-1],),
        ).fetchone()
        assert (
            row["status"] == "active"
            and row["effective_status"] == "undone"
            and row["version"] == 1
            and row["effective_version"] == 2
        )
        assert (
            row["effective_impacts"][: len(row["external_impacts"])]
            == row["external_impacts"]
        )
        assert not any(
            item.get("kind") == "shopify_reversal" for item in row["external_impacts"]
        )
        impacts = [
            item
            for item in row["effective_impacts"]
            if item.get("kind") == "shopify_reversal"
        ]
        assert len(impacts) == 1
    import psycopg

    with psycopg.connect(database, user="postgres") as db:
        reversal_impacts = db.execute(
            "SELECT external_impacts FROM operation_reversals WHERE original_operation_no=%s",
            (route.rsplit("/", 1)[-1],),
        ).fetchone()[0]
        assert reversal_impacts == impacts
    assert not flush() and shop.price == "15"
    stop(False)
    assert flush() and shop.price == "12"
    assert (
        client.get("/admin/v1" + route).json()["shopify_sync"][0]["status"] == "written"
    )
    with auth.connect() as connection:
        assert (
            connection.execute(
                "SELECT price_minor FROM variants WHERE id=%s", (variant,)
            ).fetchone()["price_minor"]
            == 1200
        )
        assert (
            connection.execute(
                "SELECT status FROM approvals WHERE id=%s", (approval_id,)
            ).fetchone()["status"]
            == "executed"
        )
    assert mutate(route + "/undo", {}, staff=reviewer).status_code == 409


def test_restores_exact_archive_and_inventory_delta_preserves_an_intervening_sale(
    reversal,
    monkeypatch,
):
    _auth, client, mutate, log, flush, _, _, _, (product, variant, batch), shop = (
        reversal
    )
    original_finish = WriteUnit._finish_operation

    def with_email_impact(unit):
        if any(
            impact.get("batch_key", "").startswith("catalog-approval-")
            for impact in unit.external_impacts
        ):
            unit.external_impacts.append({"kind": "email_sent"})
        original_finish(unit)

    monkeypatch.setattr(WriteUnit, "_finish_operation", with_email_impact)
    published = mutate(
        f"/products/{product}/publication", {"version": 1, "published": True}
    )
    assert published.status_code == 200, published.json()
    catalog = (
        f"/operations/{log(f'catalog-approval-{published.json()["approval_id"]}')}"
    )
    for _ in range(4):
        assert flush()
    assert shop.published and shop.status == "ACTIVE"
    preview = client.get("/admin/v1" + catalog).json()
    assert [step["value"] for step in preview["shopify_reversal"]] == [
        False,
        "ARCHIVED",
    ]
    assert preview["external_impacts"] == [{"kind": "email_sent"}]
    assert mutate(catalog + "/undo", {}).status_code == 200
    assert flush() and flush()
    assert not shop.published and shop.status == "ARCHIVED"

    key = str(uuid4())
    adjusted = mutate(
        "/inventory/finished/adjust",
        {"request_key": key, "variant_id": variant, "batch_id": batch, "delta": 2},
    )
    assert adjusted.status_code == 200, adjusted.json()
    assert flush() and shop.quantity == 7
    shop.quantity -= 1
    inventory = f"/operations/{log(f'inv-adjust-{key}')}"
    preview = client.get("/admin/v1" + inventory).json()
    assert preview["reversible"] and preview["shopify_reversal"][0]["value"] == -2
    done = mutate(inventory + "/undo", {})
    assert done.status_code == 200, done.json()
    assert flush() and shop.quantity == 4 and shop.adjustments == [2, -2]
    details = client.get(f"/admin/v1/inventory/variants/{variant}").json()
    assert (
        details["available_quantity"],
        details["shopify_available"],
        details["batches"][0]["quantity"],
    ) == (5, 4, 5)
    assert [
        (row["reference_type"], row["quantity_delta"]) for row in details["movements"]
    ] == [("undo", -2), ("finished_adjust", 2)]


def test_undo_checks_local_version_and_later_live_shopify_changes(reversal):
    auth, client, mutate, log, flush, _, _, _, (_, variant, _), shop = reversal
    result = mutate(
        "/products/prices",
        {
            "changes": [{"variant_id": variant, "version": 1, "price_minor": 1500}],
            "confirm_missing_cost": True,
        },
    ).json()
    assert flush() and flush()
    route = f"/operations/{log(f'catalog-approval-{result["approval_id"]}')}"
    with auth.connect() as connection:
        connection.execute("UPDATE variants SET version=3 WHERE id=%s", (variant,))
    preview = client.get("/admin/v1" + route).json()
    assert not preview["reversible"] and preview["conflicts"] == [
        {"table": "variants", "record_id": variant}
    ]
    assert mutate(route + "/undo", {}).status_code == 409
    with auth.connect() as connection:
        connection.execute("UPDATE variants SET version=2 WHERE id=%s", (variant,))
    assert mutate(route + "/undo", {}).status_code == 200
    shop.price = "19"
    assert flush() and shop.price == "19"
    assert (
        client.get("/admin/v1" + route).json()["shopify_sync"][0]["failure"]
        == "shopify_reversal_conflict"
    )


def test_production_undo_returns_material_and_blocks_if_a_piece_has_photos(reversal):
    auth, client, mutate, log, flush, _, _, _, (_, variant, _), shop = reversal
    tag = uuid4().hex
    with auth.connect() as connection:
        material = connection.execute(
            """
            WITH c AS (
              INSERT INTO components(component_no,name,dimension_refs) VALUES (%s,%s,'{}') RETURNING id
            )
            INSERT INTO materials(component_id,specification,unit) SELECT id,'{}','each' FROM c RETURNING id
        """,
            (tag, tag),
        ).fetchone()["id"]
        connection.execute(
            """
            WITH b AS (
              INSERT INTO material_batches(material_id,quantity) VALUES (%s,10) RETURNING id
            )
            INSERT INTO material_stock(batch_id,location,quantity) SELECT id,'production',10 FROM b
        """,
            (material,),
        )

    def produce(request_key=None):
        requested = {"variant_id": variant, "quantity": 2}
        plan = client.post(
            "/admin/v1/inventory/production/preview", json=requested
        ).json()
        key = request_key or str(uuid4())
        result = mutate(
            "/inventory/production",
            requested
            | {
                "preview_digest": plan["preview_digest"],
                "request_key": key,
                "acknowledge_incomplete": True,
                "actual": [{"material_id": material, "quantity": "3"}],
            },
        )
        assert result.status_code == 200, result.json()
        assert flush()
        return f"/operations/{log(f'inv-production-{key}')}", result.json()

    route, batch = produce("de3dea31-1b37-4340-9944-9f180ef4b517")
    assert shop.quantity == 7
    done = mutate(route + "/undo", {})
    assert done.status_code == 200, done.json()
    assert flush() and shop.quantity == 5
    item = client.get(f"/admin/v1/inventory/materials/{material}").json()
    assert item["production"] == 10
    assert [row["quantity_delta"] for row in item["movements"]] == [3, -3]
    with auth.connect() as connection:
        assert (
            connection.execute(
                """
            SELECT count(*) AS amount FROM pieces WHERE product_batch_id=%s AND deleted_at IS NOT NULL
        """,
                (batch["batch_id"],),
            ).fetchone()["amount"]
            == 2
        )

    route, batch = produce()
    with auth.connect() as connection:
        connection.execute(
            """
            WITH photo AS (
              INSERT INTO media_files(object_path,type,visibility,checksum)
              VALUES (%s,'piece_photo','private','synthetic') RETURNING id
            )
            INSERT INTO piece_photos(piece_id,file_id,taken_at)
            SELECT pieces.id,photo.id,now() FROM photo CROSS JOIN pieces WHERE pieces.piece_no=%s
        """,
            (uuid4().hex, batch["pieces"][0]),
        )
    preview = client.get("/admin/v1" + route).json()
    assert not preview["reversible"] and "实拍图" in preview["undo_blocked"]
    assert mutate(route + "/undo", {}).status_code == 409
    assert shop.quantity == 7
