import hashlib
import secrets
from datetime import timedelta
from uuid import uuid4

import test_admin_workspace
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb
from sqlalchemy import create_engine
from test_core_mechanisms import KeyRing, TestMaster

from app.admin import app
from app.admin.auth import SESSION_COOKIE
from app.core.crypto import Envelope
from app.core.service import ServiceLayer
from app.shopify.outbox import flush_one, record_inventory_quantity

admin_setup = test_admin_workspace.local_admin


class InventoryShop:
    def __init__(self, item, location, quantity):
        self.item, self.location, self.quantity = item, location, quantity
        self.compares = []

    def execute(self, query, variables, *, attempts):
        assert attempts == 1 and "@idempotent" in query
        if query.startswith("mutation Adjust"):
            field = "inventoryAdjustQuantities"
            change = variables["input"]["changes"][0]
            self.quantity += change["delta"]
        else:
            assert query.startswith("mutation Count")
            field = "inventorySetQuantities"
            change = variables["input"]["quantities"][0]
            self.compares.append(change["changeFromQuantity"])
            if self.quantity != change["changeFromQuantity"]:
                return {field: {"userErrors": [{"code": "CHANGE_FROM_QUANTITY_STALE"}]}}
            self.quantity = change["quantity"]
        assert (change["inventoryItemId"], change["locationId"]) == (
            self.item,
            self.location,
        )
        return {
            field: {
                "userErrors": [],
                "inventoryAdjustmentGroup": {
                    "changes": [
                        {"name": "available", "quantityAfterChange": self.quantity}
                    ],
                },
            }
        }


def insert_id(connection, query, *params):
    return connection.execute(query + " RETURNING id", params).fetchone()["id"]


def seed_inventory(connection, label, remote, item):
    product = insert_id(
        connection,
        """
        INSERT INTO products(product_code,shopify_product_id,attributeless,published)
        VALUES (%s,%s,false,false)
    """,
        label,
        f"gid://shopify/Product/{remote}",
    )
    variant = insert_id(
        connection,
        """
        INSERT INTO variants(sku,product_id,shopify_variant_id,inventory_item_id,price_minor,currency)
        VALUES (%s,%s,%s,%s,2000,'USD')
    """,
        label,
        product,
        f"gid://shopify/ProductVariant/{remote}",
        item,
    )
    component = insert_id(
        connection,
        "INSERT INTO components(component_no,name,dimension_refs) VALUES (%s,%s,'{}')",
        label,
        label,
    )
    material = insert_id(
        connection,
        "INSERT INTO materials(component_id,specification,unit,warning_quantity) VALUES (%s,'{}','each',6)",
        component,
    )
    material_batch = insert_id(
        connection,
        "INSERT INTO material_batches(material_id,quantity,received_on) VALUES (%s,10,CURRENT_DATE)",
        material,
    )
    connection.execute(
        "INSERT INTO material_stock(batch_id,location,quantity) VALUES (%s,'production',10)",
        (material_batch,),
    )
    composition = insert_id(
        connection,
        """
        INSERT INTO product_compositions(product_id,wood,fire,earth,metal,water,structure,code_version,computed_at)
        VALUES (%s,100,0,0,0,0,%s,'synthetic',now())
    """,
        product,
        Jsonb(
            {
                "parts": [
                    {
                        "slot": "珠件",
                        "component": label,
                        "material": material,
                        "quantity": 2,
                    }
                ]
            }
        ),
    )
    connection.execute(
        "UPDATE products SET composition_id=%s WHERE id=%s", (composition, product)
    )
    order = insert_id(
        connection,
        """
        WITH c AS (
          INSERT INTO customers(orfate_customer_id,status) VALUES (%s,'active') RETURNING id
        ), p AS (
          INSERT INTO profiles(profile_no,owner_customer_id,is_self,source,reminder_birthday,reminder_change)
          SELECT %s,id,true,'local',false,false FROM c RETURNING id
        ), r AS (
          INSERT INTO readings(profile_id,engine_version,computed_at,when_utc,result_enc,mode,no_recommendation,is_current)
          SELECT id,'test',now(),now(),decode('00','hex'),'synthetic',false,true FROM p RETURNING id,profile_id
        )
        INSERT INTO custom_orders(custom_order_no,profile_id,reading_id,basis,status)
        SELECT %s,profile_id,id,'{}','synthetic' FROM r
    """,
        label,
        label,
        label,
    )
    connection.execute(
        """
        INSERT INTO material_reservations(custom_order_id,material_id,quantity,status,expires_at)
        VALUES (%s,%s,3,'reserved',now()+interval '1 hour'),(%s,%s,99,'reserved',now()-interval '1 hour')
    """,
        (order, material, order, material),
    )
    return variant, material, material_batch


def test_inventory_production_transfer_and_compare_count(
    admin_setup, database, monkeypatch
):
    auth, times, client = admin_setup
    staff, _ = test_admin_workspace.employee(auth)
    key = uuid4().hex
    remote = int(key[:14], 16)
    item = f"gid://shopify/InventoryItem/{remote}"
    location = "gid://shopify/Location/429"
    monkeypatch.setenv("ORFATE_SHOPIFY_LOCATION_ID", location)
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).digest()
    engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    worker = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_worker"),
    )
    master = TestMaster()
    cipher = Envelope(master, KeyRing(master))
    service = ServiceLayer.from_database(
        engine,
        cipher,
        {
            "staff",
            "staff_permissions",
            "products",
            "variants",
            "material_stock",
            "product_batches",
            "pieces",
            "stock_movements",
        },
    )
    count_service = ServiceLayer.from_database(
        worker, cipher, {"variants", "stock_movements"}
    )
    monkeypatch.setattr(app.state, "admin_service", service, raising=False)
    fake = InventoryShop(item, location, 5)
    path = "/admin/v1/inventory"

    def mutate(route, body, *, request_key=None):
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
            path + route,
            json=body
            | {
                "request_key": str(request_key or uuid4()),
                "reason": "库存验收",
                "reauthentication": receipt,
            },
        )

    def material_state():
        response = client.get(f"{path}/materials/{material}")
        assert response.status_code == 200, response.json()
        return response.json()

    def finished():
        response = client.get(f"{path}/variants/{variant}")
        assert response.status_code == 200, response.json()
        return response.json()

    def flush():
        return flush_one(
            worker,
            fake,
            shop="shop-name.myshopify.com",
            count_service=count_service,
            on_count_stale=lambda connection, resource: record_inventory_quantity(
                connection, {"target": resource, "location": location}, fake.quantity
            ),
        )

    try:
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO admin_sessions(token_hash,staff_id,staff_version,authenticated_at,last_seen_at)
                SELECT %s,id,version,%s,%s FROM staff WHERE id=%s
            """,
                (token_hash, times[0], times[0], staff),
            )
            variant, material, material_batch = seed_inventory(
                connection, key, remote, item
            )
        with worker.begin() as connection:
            record_inventory_quantity(
                connection, {"target": item, "location": location}, fake.quantity
            )
        client.cookies.set(SESSION_COOKIE, token)
        assert client.get(f"{path}/products").status_code == 403
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO staff_permissions(staff_id,permission_key,effective_at)
                VALUES (%s,'module.inventory:write',now())
            """,
                (staff,),
            )
        listed = client.get(f"{path}/products", params={"search": key})
        assert listed.status_code == 200, listed.json()
        assert listed.json()["items"][0]["shopify_available"] == 5
        listed = client.get(f"{path}/materials", params={"search": key})
        assert listed.status_code == 200, listed.json()
        assert listed.json()["items"][0]["available"] == 7
        transfer = mutate(
            "/materials/transfer",
            {"batch_id": material_batch, "source": "production", "quantity": "2"},
        )
        assert transfer.status_code == 200, transfer.json()
        row = material_state()
        assert (
            row["production"],
            row["sample"],
            row["reserved"],
            row["available"],
        ) == (8, 2, 3, 5)
        assert [move["quantity_delta"] for move in row["movements"]] == [2, -2]
        assert (
            mutate(
                "/materials/transfer",
                {"batch_id": material_batch, "source": "production", "quantity": "6"},
            ).status_code
            == 409
        )
        loss = mutate(
            "/materials/adjust",
            {
                "batch_id": material_batch,
                "location": "sample",
                "delta": "-1",
                "sample_loss": True,
            },
        )
        assert loss.json()["classification"] == "sample_loss"

        plan = client.post(
            f"{path}/production/preview", json={"variant_id": variant, "quantity": 2}
        )
        assert plan.status_code == 200, plan.json()
        assert plan.json()["items"][0]["quantity"] == "4"
        production = {
            "variant_id": variant,
            "quantity": 2,
            "preview_digest": plan.json()["preview_digest"],
            "actual": [{"material_id": material, "quantity": "3"}],
        }
        too_much = production | {"actual": [{"material_id": material, "quantity": "6"}]}
        assert mutate("/production", too_much).status_code == 409
        request_key = uuid4()
        produced = mutate("/production", production, request_key=request_key)
        assert produced.status_code == 200, produced.json()
        assert (
            mutate("/production", production, request_key=request_key).json()
            == produced.json()
        )
        assert (
            mutate("/production", too_much, request_key=request_key).status_code == 409
        )
        pieces = produced.json()["pieces"]
        assert len(pieces) == 2 and int(pieces[1][3:]) == int(pieces[0][3:]) + 1
        row = finished()
        assert (row["available_quantity"], row["shopify_available"]) == (7, 5)
        batch = row["batches"][0]
        assert (batch["quantity"], batch["first_piece"], batch["last_piece"]) == (
            2,
            *pieces,
        )
        assert "production_cost_minor" not in batch
        assert material_state()["production"] == 5
        assert flush() and fake.quantity == 7
        assert finished()["shopify_available"] == 7

        baseline = client.get(f"{path}/variants/{variant}/count").json()
        staged = mutate("/count", baseline | {"variant_id": variant, "quantity": 9})
        assert staged.status_code == 200, staged.json()
        assert finished()["available_quantity"] == 7
        assert client.get(f"{path}/variants/{variant}/count").status_code == 409
        fake.quantity -= 1
        assert flush() and fake.quantity == 6
        row = finished()
        assert (row["available_quantity"], row["shopify_available"]) == (7, 6)
        assert row["counts"][0]["failure"] == "inventory_count_stale"
        assert all(
            move["reference_type"] != "inventory_count" for move in row["movements"]
        )
        baseline = client.get(f"{path}/variants/{variant}/count").json()
        assert baseline["expected"] == 6
        assert (
            mutate(
                "/count", baseline | {"variant_id": variant, "quantity": 8}
            ).status_code
            == 200
        )
        assert flush() and fake.quantity == 8
        row = finished()
        assert fake.compares == [7, 6]
        assert (row["available_quantity"], row["shopify_available"]) == (8, 8)
        assert row["movements"][0]["reference_type"] == "inventory_count"

        adjusted = mutate(
            "/finished/adjust",
            {"variant_id": variant, "batch_id": batch["id"], "delta": -1},
        )
        assert adjusted.status_code == 200, adjusted.json()
        assert flush() and fake.quantity == 7
        assert finished()["batches"][0]["quantity"] == 1
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO staff_permissions(staff_id,permission_key,effective_at) VALUES (%s,'field.cost',now())
            """,
                (staff,),
            )
        patched = mutate(
            f"/batches/{batch['id']}/cost",
            {
                "version": finished()["batches"][0]["version"],
                "production_cost_minor": 350,
            },
        )
        assert patched.status_code == 200, patched.json()
        assert finished()["batches"][0]["production_cost_minor"] == 350
        with auth.connect() as connection:
            changes = connection.execute(
                """
                SELECT field_name,reason FROM admin_change_audit WHERE table_name='variants' AND record_id=%s
                AND field_name='available_quantity'
            """,
                (variant,),
            ).fetchall()
        assert len(changes) == 3 and all(
            change["reason"] == "库存验收" for change in changes
        )
    finally:
        with auth.connect() as connection:
            connection.execute(
                "UPDATE shopify_outbox SET status='skipped' WHERE status='pending' AND payload->>'target'=%s",
                (item,),
            )
        engine.dispose()
        worker.dispose()
