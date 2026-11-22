import base64
import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import pytest
import test_admin_workspace
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb
from sqlalchemy import create_engine
from test_core_mechanisms import KeyRing, TestMaster

from app.admin import app as admin_app
from app.admin.auth import SESSION_COOKIE
from app.core.crypto import Envelope
from app.core.service import Actor, ServiceLayer
from app.intake import app as intake_app
from app.intake.routes import NAMES, runtime
from app.pieces.numbering import allocate
from intake import local

admin_setup = test_admin_workspace.local_admin


def batches(auth, counts):
    result = []
    with auth.connect() as connection:
        for size in counts:
            product = connection.execute(
                """
                INSERT INTO products(product_code,attributeless,published)
                VALUES (%s,true,false) RETURNING id
            """,
                (uuid4().hex,),
            ).fetchone()["id"]
            for _ in range(size):
                result.append(
                    connection.execute(
                        """
                    INSERT INTO product_batches(batch_no,product_id,quantity,stocked_at)
                    VALUES (%s,%s,2,now()) RETURNING id,product_id
                """,
                        (uuid4().hex, product),
                    ).fetchone()
                )
    return result


@pytest.fixture
def operator(admin_setup, monkeypatch):
    auth, times, client = admin_setup
    staff, _ = test_admin_workspace.employee(auth, "super_admin")
    token = secrets.token_urlsafe(32)
    hashed = hashlib.sha256(token.encode()).digest()
    with auth.connect() as connection:
        connection.execute(
            """
            INSERT INTO admin_sessions(token_hash,staff_id,staff_version,authenticated_at,last_seen_at)
            SELECT %s,id,version,%s,%s FROM staff WHERE id=%s
        """,
            (hashed, times[0], times[0], staff),
        )
    client.cookies.set(SESSION_COOKIE, token)
    engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    master = TestMaster()
    cipher = Envelope(master, KeyRing(master))
    service = ServiceLayer.from_database(
        engine, cipher, {"staff", "staff_permissions", "pieces", "settings"}
    )
    monkeypatch.setattr(admin_app.state, "admin_service", service, raising=False)

    def receipt():
        proof = secrets.token_urlsafe(32)
        with auth.connect() as connection:
            connection.execute(
                """
                UPDATE admin_sessions SET reauth_hash=%s,reauth_until=%s WHERE token_hash=%s
            """,
                (
                    hashlib.sha256(proof.encode()).digest(),
                    times[0] + timedelta(minutes=5),
                    hashed,
                ),
            )
        return proof

    try:
        yield auth, client, service, Actor("staff", staff), receipt
    finally:
        engine.dispose()


def test_piece_counter_concurrent_allocation_and_scope(operator):
    auth, client, service, actor, receipt = operator
    path = "/admin/v1/pieces/numbering"
    original = client.get(path).json()
    prefix = "PX" + uuid4().hex[:6].upper()
    runs = batches(auth, [5, 1])
    style = runs[0]["product_id"]
    gate = Barrier(4)

    def configure(start, *, scoped=True):
        current = client.get(path).json()
        response = client.post(
            path,
            json={
                "prefix": prefix,
                "by_product": scoped,
                "start_at": start,
                "version": current["version"],
                "reason": "Test numbering scope",
                "reauthentication": receipt(),
            },
        )
        assert response.status_code == 200, response.json()

    def allocate_two(batch):
        gate.wait(15)
        with service.transaction(actor, "inventory.production") as unit:
            return allocate(unit, batch, 2)

    try:
        configure(42)
        with ThreadPoolExecutor(max_workers=4) as pool:
            allocated = list(pool.map(allocate_two, runs[:4]))
        assert sorted(number for pair in allocated for number in pair) == [
            f"{prefix}-{style}-{number:08d}" for number in range(42, 50)
        ]
        assert all(
            int(pair[1].rsplit("-", 1)[-1]) - int(pair[0].rsplit("-", 1)[-1]) == 1
            for pair in allocated
        )
        configure(90)
        with (
            pytest.raises(RuntimeError, match="test rollback"),
            service.transaction(actor, "inventory.production") as unit,
        ):
            assert allocate(unit, runs[4], 2)[0] == f"{prefix}-{style}-00000050"
            raise RuntimeError("test rollback")
        with service.transaction(actor, "inventory.production") as unit:
            assert allocate(unit, runs[4], 1) == [f"{prefix}-{style}-00000050"]
            assert allocate(unit, runs[5], 1) == [
                f"{prefix}-{runs[5]['product_id']}-00000090"
            ]
        configure(7, scoped=False)
        with service.transaction(actor, "inventory.production") as unit:
            assert allocate(unit, runs[5], 1) == [f"{prefix}-00000007"]
        assert (
            client.get("/admin/v1/pieces", params={"search": prefix.lower()}).json()[
                "items"
            ][0]["piece_no"]
            == f"{prefix}-00000007"
        )
    finally:
        with auth.connect() as connection:
            connection.execute(
                """
                UPDATE settings SET value=%s, version=version+1 WHERE setting_key='pieces.numbering'
            """,
                (Jsonb({k: v for k, v in original.items() if k != "version"}),),
            )


def test_local_piece_photo_commit_scoped_to_eligible_and_private_pieces(
    operator, database, tmp_path, monkeypatch
):
    auth, admin, service, actor, receipt = operator
    intake_engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_intake"),
    )
    intake_service = ServiceLayer.from_database(intake_engine, service.cipher, NAMES)
    monkeypatch.setitem(
        intake_app.dependency_overrides, runtime, lambda: intake_service
    )
    monkeypatch.setattr(local, "ROOT", tmp_path)
    monkeypatch.setenv("ORFATE_INTAKE_STAGING_DIR", str(tmp_path / "private"))
    monkeypatch.delenv("ORFATE_INTAKE_MEDIA_BUCKET", raising=False)
    token = admin.post(
        "/admin/v1/auth/intake-token", json={"reauthentication": receipt()}
    ).json()["token"]
    batch = batches(auth, [1])[0]
    with service.transaction(actor, "inventory.production") as unit:
        valid, rejected = allocate(unit, batch, 2)
    with auth.connect() as connection:
        valid_id, bad_id = [
            connection.execute(
                "SELECT id FROM pieces WHERE piece_no=%s", (number,)
            ).fetchone()["id"]
            for number in (valid, rejected)
        ]
        connection.execute(
            "UPDATE pieces SET status='retired',version=version+1 WHERE id=%s",
            (bad_id,),
        )

    batch_no, first, second = (str(uuid4()) for _ in range(3))
    path = f"/drafts/{batch_no}"
    origin = {"Origin": "http://127.0.0.1"}
    data = BytesIO()
    Image.new("RGB", (12, 12), "red").save(data, format="JPEG")
    image = base64.b64encode(data.getvalue()).decode()
    entries = [
        {"piece_no": valid, "files": [first], "taken_at": "2026-11-21T11:05:00+00:00"},
        {"piece_no": rejected, "files": [second]},
    ]
    draft = {
        "kind": "piece_photo",
        "entries": entries,
        "images": {first: image, second: image},
    }

    def count_publications():
        with auth.connect() as connection:
            return connection.execute(
                "SELECT count(*) AS count FROM piece_photos WHERE piece_id=%s",
                (valid_id,),
            ).fetchone()["count"]

    try:
        with (
            TestClient(intake_app) as remote_app,
            TestClient(
                local.app, base_url="http://127.0.0.1", headers=origin
            ) as desktop,
        ):

            def remote(method, route, token, body=None):
                response = remote_app.request(
                    method,
                    "/intake/v1" + route,
                    headers={"Authorization": "Bearer " + token},
                    json=body,
                )
                if not response.is_success:
                    raise HTTPException(response.status_code, response.json()["error"])
                return response.json()

            monkeypatch.setattr(local, "remote", remote)
            assert desktop.put(path, json=draft).status_code == 200
            denied = desktop.post(path + "/preview", json={"token": token})
            assert denied.status_code == 422, denied.json()
            assert (
                denied.json()["detail"]["details"]["rows"][0]["code"]
                == "invalid_piece_target"
            )
            assert count_publications() == 0
            draft["entries"] = [entries[0] | {"files": [first, second]}]
            assert desktop.put(path, json=draft).status_code == 200
            accepted = desktop.post(path + "/preview", json={"token": token})
            assert accepted.status_code == 200, accepted.json()
            assert "piece_id" not in accepted.json()["entries"][0]
            old_signature = accepted.json()["preview_digest"]
            with auth.connect() as connection:
                connection.execute(
                    "UPDATE pieces SET status='retired',version=version+1 WHERE id=%s",
                    (valid_id,),
                )
            request = {"token": token, "preview_digest": old_signature}
            assert desktop.post(path + "/commit", json=request).status_code == 422
            assert count_publications() == 0
            with auth.connect() as connection:
                connection.execute(
                    "UPDATE pieces SET status='allocated',version=version+1 WHERE id=%s",
                    (valid_id,),
                )
            assert desktop.post(path + "/commit", json=request).status_code == 409
            accepted = desktop.post(path + "/preview", json={"token": token})
            request["preview_digest"] = accepted.json()["preview_digest"]
            committed = desktop.post(path + "/commit", json=request)
            assert committed.status_code == 200, committed.json()
            assert (
                desktop.post(path + "/commit", json=request).json() == committed.json()
            )
        photos = committed.json()["created"][0]["photo_ids"]
        assert count_publications() == len(photos) == 2
        row = admin.get(f"/admin/v1/pieces/{valid_id}").json()
        assert row["status"] == "allocated" and {
            photo["id"] for photo in row["photos"]
        } == set(photos)
        assert row["photos"][0]["taken_at"].startswith("2026-11-21T11:05:00")
        photo = admin.get(f"/admin/v1/pieces/{valid_id}/photos/{photos[0]}")
        assert photo.status_code == 200, photo.text if photo.status_code != 200 else ""
        assert (
            photo.headers["content-type"] == "image/jpeg"
            and photo.headers["cache-control"] == "no-store"
        )
        assert (
            admin.get(f"/admin/v1/pieces/{bad_id}/photos/{photos[0]}").status_code
            == 404
        )
        admin.cookies.clear()
        assert (
            admin.get(f"/admin/v1/pieces/{valid_id}/photos/{photos[0]}").status_code
            == 401
        )
    finally:
        intake_engine.dispose()
