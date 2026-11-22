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
from app.admin.governance_routes import approval_runtime
from app.admin_system.governance import approval_service
from app.catalog import display_attributes
from app.core.crypto import Envelope
from app.core.service import Actor, ServiceLayer
from app.shopify.outbox import current_catalog_price, flush_one

admin_setup = test_admin_workspace.local_admin


@pytest.mark.parametrize(
    ("shares", "options", "expected"),
    [
        ({"wood": 100}, {}, ["木"]),
        ({"wood": 20, "fire": 55, "earth": 25}, {}, ["火", "土", "木"]),
        ({"wood": 89, "fire": 9, "earth": 2}, {}, ["木"]),
        (
            {"water": 10, "wood": 10, "metal": 10, "fire": 10, "earth": 10},
            {},
            ["木", "火", "土", "金", "水"],
        ),
        ({"wood": 100}, {"attributeless": True}, []),
        ({"wood": 80, "fire": 20}, {"minimum": 30}, ["木"]),
    ],
)
def test_display_attributes(shares, options, expected):
    assert display_attributes(shares, **options) == expected


def test_catalog_price_approval_and_publication(admin_setup, database, monkeypatch):
    auth, times, client = admin_setup
    operator, _ = test_admin_workspace.employee(auth)
    reviewer, _ = test_admin_workspace.employee(auth, level="super_admin")
    marker = uuid4().hex
    shop_gid = int(marker[:14], 16)
    monkeypatch.setenv("ORFATE_SHOPIFY_PUBLICATION_ID", "gid://shopify/Publication/12")
    monkeypatch.setenv("ORFATE_SHOPIFY_SHOP_DOMAIN", "shop-name.myshopify.com")
    monkeypatch.setenv("ORFATE_SHOPIFY_LOCATION_ID", "gid://shopify/Location/42")
    redis_port = os.environ.get("ORFATE_TEST_REDIS_PORT")
    if not redis_port:
        pytest.skip("Catalog approval test requires a disposable Redis instance")
    monkeypatch.setenv("ORFATE_CELERY_BROKER_URL", f"redis://127.0.0.1:{redis_port}/0")
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).digest()
    engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    worker_engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_worker"),
    )
    master = TestMaster()
    cipher = Envelope(master, KeyRing(master))
    tables = {
        "staff",
        "staff_permissions",
        "products",
        "variants",
        "settings",
        "approvals",
        "approval_rules",
        "alerts",
    }
    admin_service = ServiceLayer.from_database(engine, cipher, tables)
    worker_service = ServiceLayer.from_database(worker_engine, cipher, tables)
    monkeypatch.setattr(app.state, "admin_service", admin_service, raising=False)
    path = "/admin/v1/products"

    def mutate(url, body):
        receipt = secrets.token_urlsafe(32)
        with auth.connect() as connection:
            connection.execute(
                """
                UPDATE admin_sessions SET reauth_hash=%s,reauth_until=%s WHERE token_hash=%s
            """,
                (
                    hashlib.sha256(receipt.encode()).digest(),
                    times[0] + timedelta(minutes=5),
                    token_hash,
                ),
            )
        return client.post(
            url,
            json=body | {"reason": "Catalog integration", "reauthentication": receipt},
        )

    def queued(approval_id):
        with auth.connect() as connection:
            return connection.execute(
                """
                SELECT action,payload FROM shopify_outbox WHERE batch_key=%s ORDER BY position
            """,
                (f"catalog-approval-{approval_id}",),
            ).fetchall()

    try:
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO admin_sessions (token_hash,staff_id,staff_version,authenticated_at,last_seen_at)
                SELECT %s,id,version,%s,%s FROM staff WHERE id=%s
            """,
                (token_hash, times[0], times[0], operator),
            )
            product = connection.execute(
                """
                INSERT INTO products (product_code,shopify_product_id,attributeless,published)
                VALUES (%s,%s,false,false) RETURNING id
            """,
                (marker, f"gid://shopify/Product/{shop_gid}"),
            ).fetchone()["id"]
            variant = connection.execute(
                """
                INSERT INTO variants (sku,product_id,shopify_variant_id,price_minor,currency)
                VALUES (%s,%s,%s,1200,'USD') RETURNING id
            """,
                (f"sku-{marker}", product, f"gid://shopify/ProductVariant/{shop_gid}"),
            ).fetchone()["id"]
        client.cookies.set(SESSION_COOKIE, token)
        assert client.get(path).status_code == 403
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO staff_permissions (staff_id,permission_key,effective_at)
                VALUES (%s,'module.products:write',now())
            """,
                (operator,),
            )
        result = client.get(path, params={"search": marker, "pending": True})
        assert result.status_code == 200, result.json()
        assert result.json()["items"][0]["composition_status"] == "pending"
        detail = client.get(f"{path}/{product}")
        assert detail.status_code == 200, detail.json()
        assert detail.json()["shopify_url"].endswith(f"/admin/products/{shop_gid}")
        assert (
            mutate(
                f"{path}/{product}/publication", {"version": 1, "published": True}
            ).status_code
            == 422
        )
        marker_change = mutate(
            f"{path}/{product}/attributeless", {"version": 1, "attributeless": True}
        )
        assert marker_change.status_code == 200, marker_change.json()
        publish = mutate(
            f"{path}/{product}/publication", {"version": 2, "published": True}
        )
        assert publish.status_code == 200, publish.json()
        assert publish.json()["status"] == "executed"
        assert [item["action"] for item in queued(publish.json()["approval_id"])] == [
            "product_status",
            "publication",
        ]
        assert (
            mutate(
                f"{path}/{product}/attributeless",
                {"version": 3, "attributeless": False},
            ).status_code
            == 422
        )

        body = {"changes": [{"variant_id": variant, "version": 1, "price_minor": 1500}]}
        clean = client.post(f"{path}/prices/preview", json=body)
        assert clean.status_code == 200, clean.json()
        assert clean.json()["items"][0]["needs_confirmation"]
        assert "highest_cost_minor" not in clean.json()["items"][0]
        assert mutate(f"{path}/prices", body).status_code == 422
        single = mutate(f"{path}/prices", body | {"confirm_missing_cost": True})
        assert single.json()["status"] == "executed", single.json()
        assert queued(single.json()["approval_id"])[0]["payload"]["value"] == "15"

        with auth.connect() as connection:
            for name, cost, quantity in [
                ("low", 400, 1),
                ("high", 1400, 1),
                ("depleted", 9000, 0),
            ]:
                connection.execute(
                    """
                    INSERT INTO product_batches (batch_no,product_id,variant_id,quantity,production_cost_minor,currency,stocked_at)
                    VALUES (%s,%s,%s,%s,%s,'USD',now())
                """,
                    (f"{marker}-{name}", product, variant, quantity, cost),
                )
            connection.execute(
                """
                INSERT INTO staff_permissions (staff_id,permission_key,effective_at)
                VALUES (%s,'field.cost',now()),(%s,'field.margin',now())
            """,
                (operator, operator),
            )
        body["changes"][0].update(version=2, price_minor=1300)
        denied = client.post(f"{path}/prices/preview", json=body).json()["items"][0]
        assert denied["highest_cost_minor"] == 1400 and denied["blocked"]
        assert mutate(f"{path}/prices", body).status_code == 422
        body["changes"][0]["price_minor"] = 1600
        bulk = mutate(f"{path}/prices", body | {"bulk": True})
        assert bulk.json()["status"] == "pending", bulk.json()
        approval_id = bulk.json()["approval_id"]
        assert queued(approval_id) == []
        with approval_runtime() as cache:
            approval_service(admin_service, cache).approve(
                Actor("staff", reviewer), approval_id, reauthenticated=True
            )
            applied = approval_service(worker_service, cache).execute_due(approval_id)
        assert applied["status"] == "executed"
        assert queued(approval_id)[0]["payload"]["value"] == "16"
        with worker_engine.begin() as connection:
            assert current_catalog_price(connection, queued(approval_id)[0]["payload"])
        detail = client.get(f"{path}/{product}").json()
        assert detail["variants"][0]["price_minor"] == 1600
        assert any(
            row["reason"] == "Catalog integration" and row["new_value"] == 1600
            for row in detail["history"]
        )

        with auth.connect() as connection:
            connection.execute(
                """
                UPDATE shopify_outbox SET status='skipped' WHERE status='pending' AND batch_key=ANY(%s)
            """,
                (
                    [
                        f"catalog-approval-{publish.json()['approval_id']}",
                        f"catalog-approval-{single.json()['approval_id']}",
                    ],
                ),
            )
            connection.execute(
                """
                UPDATE product_batches SET production_cost_minor=1700 WHERE batch_no=%s
            """,
                (f"{marker}-high",),
            )
        assert flush_one(worker_engine, None, shop="shop-name.myshopify.com")
        assert (
            client.get(f"{path}/{product}").json()["sync"][0]["failure"]
            == "shopify_price_cost_changed"
        )
        with auth.connect() as connection:
            connection.execute(
                "UPDATE product_batches SET production_cost_minor=1400 WHERE batch_no=%s",
                (f"{marker}-high",),
            )
        body["changes"][0]["version"] = 3
        assert client.post(f"{path}/prices/preview", json=body).json()["items"][0][
            "retry_sync"
        ]
        recovered = mutate(f"{path}/prices", body)
        assert recovered.json()["status"] == "executed", recovered.json()
        assert queued(recovered.json()["approval_id"])[0]["payload"]["value"] == "16"

        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO shopify_drift(resource_gid,field,expected,observed)
                VALUES (%s,'price',%s,%s)
            """,
                (f"gid://shopify/ProductVariant/{shop_gid}", Jsonb("16"), Jsonb("19")),
            )
        drift_id = client.get(f"{path}/{product}").json()["drifts"][0]["id"]
        restored = mutate(
            f"{path}/{product}/drift/{drift_id}", {"resolution": "restore"}
        )
        assert restored.status_code == 200, restored.json()
        after_restore = client.get(f"{path}/{product}").json()
        assert after_restore["drifts"] == []
        assert any(
            row["field_name"] == "resolution" for row in after_restore["history"]
        )
    finally:
        with auth.connect() as connection:
            connection.execute(
                """
                UPDATE shopify_outbox SET status='skipped'
                WHERE status='pending' AND payload->>'target'=ANY(%s)
            """,
                (
                    [
                        f"gid://shopify/Product/{shop_gid}",
                        f"gid://shopify/ProductVariant/{shop_gid}",
                    ],
                ),
            )
        engine.dispose()
        worker_engine.dispose()
