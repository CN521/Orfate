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
from app.algorithms.reference import composition
from app.algorithms.workbench import population
from app.core.crypto import Envelope
from app.core.service import ServiceLayer

admin_setup = test_admin_workspace.local_admin


def test_workbench_reference_parity_and_batch_undo(admin_setup, monkeypatch):
    auth, times, client = admin_setup
    staff, _ = test_admin_workspace.employee(auth)
    marker = uuid4().hex
    engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    master = TestMaster()
    service = ServiceLayer.from_database(
        engine,
        Envelope(master, KeyRing(master)),
        {
            "staff",
            "staff_permissions",
            "products",
            "product_compositions",
            "shopify_mirror_products",
        },
    )
    monkeypatch.setattr(app.state, "admin_service", service, raising=False)
    path = "/admin/v1/composition"
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).digest()
    now = times[0]
    read = "module.composition:read"
    write = "module.composition:write"
    try:
        with auth.connect() as connection:
            ids = [
                connection.execute(
                    """
                    INSERT INTO products (product_code,attributeless,published) VALUES (%s,false,false) RETURNING id
                """,
                    (f"{marker}-{i}",),
                ).fetchone()["id"]
                for i in range(2)
            ]
            tag = connection.execute(
                """
                INSERT INTO tags (dimension,name) VALUES ('material',%s) RETURNING id
            """,
                (marker,),
            ).fetchone()["id"]
            version = connection.execute(
                """
                INSERT INTO tag_versions (tag_id,revision,wood,fire,earth,metal,water)
                VALUES (%s,1,70,30,0,0,0) RETURNING id
            """,
                (tag,),
            ).fetchone()["id"]
            connection.execute(
                "UPDATE tags SET current_version_id=%s WHERE id=%s", (version, tag)
            )
            component = connection.execute(
                """
                INSERT INTO components (component_no,name,dimension_refs) VALUES (%s,%s,%s) RETURNING id
            """,
                (marker, marker, Jsonb({"material": [[str(tag), 1]]})),
            ).fetchone()["id"]
            material = connection.execute(
                """
                INSERT INTO materials (component_id,specification,unit) VALUES (%s,%s,'each') RETURNING id
            """,
                (component, Jsonb({"shape": "round", "diameter_mm": "5"})),
            ).fetchone()["id"]
            preset = connection.execute(
                "INSERT INTO presets (name) VALUES (%s) RETURNING id", (marker,)
            ).fetchone()["id"]
            preset_revision = connection.execute(
                """
                INSERT INTO preset_versions (preset_id,revision,slots) VALUES (%s,1,%s) RETURNING id
            """,
                (
                    preset,
                    Jsonb([{"slot": "主件", "share": 100, "dims": {"material": 1}}]),
                ),
            ).fetchone()["id"]
            connection.execute(
                "UPDATE presets SET current_version_id=%s WHERE id=%s",
                (preset_revision, preset),
            )
            connection.execute(
                """
                INSERT INTO admin_sessions (token_hash,staff_id,staff_version,authenticated_at,last_seen_at)
                SELECT %s,id,version,%s,%s FROM staff WHERE id=%s
            """,
                (token_hash, now, now, staff),
            )
        client.cookies.set(SESSION_COOKIE, token)

        def permission(key):
            with auth.connect() as connection:
                connection.execute(
                    """
                    INSERT INTO staff_permissions (staff_id,permission_key,effective_at) VALUES (%s,%s,now())
                """,
                    (staff, key),
                )

        def mutate(url, body):
            receipt = secrets.token_urlsafe(32)
            with auth.connect() as connection:
                connection.execute(
                    """
                    UPDATE admin_sessions SET reauth_hash=%s,reauth_until=%s WHERE token_hash=%s
                """,
                    (
                        hashlib.sha256(receipt.encode()).digest(),
                        now + timedelta(minutes=5),
                        token_hash,
                    ),
                )
            return client.post(
                url,
                json=body
                | {"reason": "Synthetic workbench test", "reauthentication": receipt},
            )

        assert client.get(path + "/products").status_code == 403
        permission(read)
        listed = client.get(path + "/products?pending=true").json()
        assert {row["id"] for row in listed} >= set(ids)
        applied = client.post(
            path + f"/presets/{preset}/apply",
            json={
                "preset_version": preset_revision,
                "components": {"主件": marker},
            },
        )
        assert applied.status_code == 200, applied.json()
        design = applied.json() | {"share_basis": "manual", "keep": ["wood", "fire"]}
        design["parts"][0].update({"material": material, "quantity": 3})
        count = client.post(
            path + "/prefill",
            json={
                "parts": [
                    design["parts"][0],
                    design["parts"][0] | {"slot": "次件", "quantity": 1},
                ],
                "basis": "count",
                "fixed": {"次件": 20},
            },
        )
        assert count.json()["shares"] == {"主件": 80.0, "次件": 20.0}
        area = client.post(
            path + "/prefill",
            json={
                "parts": [
                    design["parts"][0],
                    design["parts"][0] | {"slot": "次件", "quantity": 1},
                ],
                "basis": "area",
            },
        )
        assert area.json()["shares"] == {"主件": 75.0, "次件": 25.0}
        missing = client.post(
            path + "/prefill",
            json={
                "parts": [design["parts"][0] | {"material": None}],
                "basis": "area",
            },
        )
        assert missing.json()["needs_manual"] == ["主件"]

        reference = composition()
        lib = reference.Library()
        lib.set_tag(str(tag), "材质", {"木": 70, "火": 30, "土": 0, "金": 0, "水": 0})
        lib.set_component(marker, marker, {"材质": [(str(tag), 1)]})
        expected = reference.compute_product(
            lib,
            {
                "parts": [
                    {
                        "slot": "主件",
                        "component": marker,
                        "share": 100,
                        "dims": {"材质": 1},
                    }
                ],
                "keep": ["木", "火"],
            },
        )
        population_data, _ = population()
        expected_precheck = reference.design_preview(
            expected["composition"], population_data, expected["untruncated"]
        )
        original = {}
        for product_id in ids:
            url = path + f"/products/{product_id}"
            preview = client.post(url + "/preview", json=design | {"version": 1})
            assert preview.status_code == 200, preview.json()
            result = preview.json()
            assert result["composition"] == reference.to_en(expected["composition"])
            assert result["untruncated"] == reference.to_en(expected["untruncated"])
            assert {
                key: result["precheck"][key] for key in expected_precheck
            } == expected_precheck
            assert result["precheck"]["population"]["size"] == 10_000
            assert result["materials"]["items"][0]["quantity"] == 3
            payload = {
                "design": design,
                "version": 1,
                "preview_digest": result["preview_digest"],
            }
            if product_id == ids[0]:
                assert mutate(url + "/save", payload).status_code == 403
                permission(write)
            saved = mutate(url + "/save", payload)
            assert saved.status_code == 200, saved.json()
            original[product_id] = saved.json()["id"]
            assert client.get(url).json()["composition_id"] == original[product_id]
        with auth.connect() as connection:
            v2 = connection.execute(
                """
                INSERT INTO tag_versions (tag_id,revision,wood,fire,earth,metal,water)
                VALUES (%s,2,40,60,0,0,0) RETURNING id
            """,
                (tag,),
            ).fetchone()["id"]
            connection.execute(
                "UPDATE tags SET current_version_id=%s,version=version+1 WHERE id=%s",
                (v2, tag),
            )
        stale = client.get(path + "/stale").json()
        assert {item["id"] for item in stale["items"]} >= set(ids)
        selection = {"product_ids": ids}
        batch_preview = client.post(path + "/batch/preview", json=selection).json()
        with auth.connect() as connection:
            connection.execute(
                "UPDATE products SET version=version+1 WHERE id=%s", (ids[1],)
            )
        conflict = mutate(
            path + "/batch/commit",
            selection | {"preview_digest": batch_preview["preview_digest"]},
        )
        assert conflict.status_code == 409, conflict.json()
        for product_id in ids:
            assert (
                client.get(path + f"/products/{product_id}").json()["composition_id"]
                == original[product_id]
            )
        batch_preview = client.post(path + "/batch/preview", json=selection).json()
        outcome = mutate(
            path + "/batch/commit",
            selection | {"preview_digest": batch_preview["preview_digest"]},
        )
        assert outcome.status_code == 200, outcome.json()
        assert outcome.json()["items"][0]["composition"]["wood"] == 40
        operation = outcome.json()["operation_no"]
        log_path = f"/admin/v1/operations/{operation}"
        assert client.get(log_path).json()["batch_no"] == outcome.json()["batch_no"]
        with auth.connect() as connection:
            connection.execute(
                """
                UPDATE staff_permissions SET deleted_at=now(),version=version+1
                WHERE staff_id=%s AND permission_key=%s AND deleted_at IS NULL
            """,
                (staff, write),
            )
        assert not client.get(log_path).json()["reversible"]
        assert mutate(log_path + "/undo", {}).status_code == 409
        permission(write)
        reverted = mutate(log_path + "/undo", {})
        assert reverted.status_code == 200, reverted.json()
        for product_id in ids:
            url = path + f"/products/{product_id}"
            assert client.get(url).json()["composition_id"] == original[product_id]
            assert client.get(url).json()["composition"]["wood"] == 70
            assert len(client.get(url + "/history").json()) == 2
    finally:
        engine.dispose()
