import base64
import hashlib
import json
import secrets
from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import numpy as np
import psycopg
import pytest
import test_admin_workspace
from fastapi.testclient import TestClient
from PIL import Image
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy import create_engine
from test_admin_workspace import employee
from test_core_mechanisms import KeyRing, TestMaster

from app.admin.auth import SESSION_COOKIE
from app.algorithms.composition_adapter import calculate_color
from app.core.crypto import Envelope
from app.core.service import ServiceLayer
from app.intake import app
from app.intake.routes import NAMES, runtime
from intake import local
from intake.calibration import fit_chart

admin_setup = test_admin_workspace.local_admin


def test_color_chart_fit_rejects_mismatched_targets():
    generator = np.random.default_rng(42)
    values = generator.uniform(0.12, 0.78, (24, 3))
    truth = np.array([[45, 21, 1.7], [35, 72, 11], [16, 7, 95]])
    reference = values @ truth
    fitted, worst = fit_chart(values, reference, 0.01)
    assert np.allclose(fitted, truth)
    assert worst < 1e-10
    reference[1] = reference[18]
    with pytest.raises(ValueError, match="请重拍"):
        fit_chart(values, reference, 0.01)


def test_local_draft_survives_network_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "ROOT", tmp_path)
    monkeypatch.delenv("ORFATE_INTAKE_URL", raising=False)
    batch = uuid4()
    draft = {"kind": "component", "entries": [{"name": "Synthetic component"}]}
    with TestClient(local.app, base_url="http://127.0.0.1") as client:
        path = f"/drafts/{batch}"
        assert client.put(path, json=draft).status_code == 403
        origin = {"Origin": "http://127.0.0.1"}
        assert client.put(path, json=draft, headers=origin).status_code == 200
        assert (
            client.post(
                path + "/preview",
                json={"token": secrets.token_urlsafe(32)},
                headers=origin,
            ).status_code
            == 422
        )
        assert client.get(path).json()["entries"] == draft["entries"]
        assert "本地录入" in client.get("/").text


def test_intake_preview_atomic_commit_and_token_scope(
    database, admin_setup, tmp_path, monkeypatch
):
    auth, times, operator = admin_setup
    staff_id, _ = employee(auth)
    session, ticket = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    now = times[0]
    with auth.connect() as connection:
        connection.execute(
            """
            INSERT INTO admin_sessions (token_hash, staff_id, staff_version, authenticated_at,
                last_seen_at, reauth_hash, reauth_until)
            SELECT %s,id,version,%s,%s,%s,%s FROM staff WHERE id=%s
        """,
            (
                hashlib.sha256(session.encode()).digest(),
                now,
                now,
                hashlib.sha256(ticket.encode()).digest(),
                now + timedelta(minutes=2),
                staff_id,
            ),
        )
    operator.cookies.set(SESSION_COOKIE, session)
    issue = "/admin/v1/auth/intake-token"
    assert operator.post(issue, json={"reauthentication": ticket}).status_code == 403
    with auth.connect() as connection:
        connection.execute(
            """
            INSERT INTO staff_permissions (staff_id,permission_key,effective_at) VALUES (%s,'intake.submit',now())
        """,
            (staff_id,),
        )
    grant = operator.post(issue, json={"reauthentication": ticket})
    assert grant.status_code == 200, grant.json()
    assert grant.json()["expires_in"] == 3600
    assert operator.post(issue, json={"reauthentication": ticket}).status_code == 403
    headers = {"Authorization": "Bearer " + grant.json()["token"]}
    engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(database, user="role_intake"),
    )
    master = TestMaster()
    service = ServiceLayer.from_database(
        engine, Envelope(master, KeyRing(master)), NAMES
    )
    monkeypatch.setitem(app.dependency_overrides, runtime, lambda: service)
    monkeypatch.setenv("ORFATE_INTAKE_STAGING_DIR", str(tmp_path))
    code = uuid4().hex
    batch, photo = uuid4(), uuid4()
    base = "/intake/v1/batches"
    path = f"{base}/{batch}"
    xyz = [[19.01, 20.0, 21.78], [19.2, 20.4, 21.6]]
    with auth.connect() as connection:
        component_id = connection.execute(
            "INSERT INTO components (component_no,name,dimension_refs) VALUES (%s,'Fixture','{}') RETURNING id",
            (code,),
        ).fetchone()["id"]
        material_id = connection.execute(
            "INSERT INTO materials (component_id,specification,unit) VALUES (%s,'{}','each') RETURNING id",
            (component_id,),
        ).fetchone()["id"]
        target = connection.execute(
            "INSERT INTO material_batches (material_id,quantity) VALUES (%s,2) RETURNING id",
            (material_id,),
        ).fetchone()["id"]
        order_id = connection.execute(
            "INSERT INTO purchase_orders (purchase_order_no,status) VALUES (%s,'received') RETURNING id",
            (code,),
        ).fetchone()["id"]
        line_id = connection.execute(
            """
            INSERT INTO purchase_order_lines (purchase_order_id,material_id,quantity,received_quantity,unit_price_minor,currency)
            VALUES (%s,%s,2,2,50,'USD') RETURNING id
        """,
            (order_id, material_id),
        ).fetchone()["id"]
        connection.execute(
            """
            INSERT INTO purchase_receipts (receipt_key,purchase_order_line_id,quantity,location,inspection,color_status,material_batch_id,recorded_by)
            VALUES (%s,%s,2,'production','checked','measure',%s,%s)
        """,
            (str(uuid4()), line_id, target, staff_id),
        )
    valid = {
        "swatch_no": code,
        "material_batch_id": target,
        "samples_xyz": xyz,
        "layers": ["white"],
        "files": [str(photo)],
    }
    try:
        with TestClient(app, headers=headers) as client:
            assert (
                client.post(
                    base, json={"batch_no": str(batch), "kind": "color"}
                ).status_code
                == 200
            )
            image = BytesIO()
            Image.new("RGB", (64, 48), "white").save(image, format="TIFF")
            upload = f"{path}/files/{photo}"
            assert (
                client.put(
                    upload, json={"data": base64.b64encode(image.getvalue()).decode()}
                ).status_code
                == 422
            )
            image = BytesIO()
            Image.new("RGB", (64, 48), "white").save(image, format="JPEG")
            assert (
                client.put(
                    upload, json={"data": base64.b64encode(image.getvalue()).decode()}
                ).status_code
                == 200
            )
            assert (
                client.put(
                    path + "/entries",
                    json={"entries": [valid, {"swatch_no": "invalid"}]},
                ).status_code
                == 200
            )
            invalid = client.post(path + "/preview")
            assert invalid.status_code == 422, invalid.json()
            assert invalid.json()["error"]["details"]["rows"][0]["row"] == 2
            with auth.connect() as connection:
                assert (
                    connection.execute(
                        "SELECT id FROM swatches WHERE swatch_no=%s", (code,)
                    ).fetchone()
                    is None
                )
                assert (
                    connection.execute(
                        "SELECT id FROM media_files WHERE object_path LIKE %s",
                        (f"intake/{batch}/%",),
                    ).fetchone()
                    is None
                )
            assert (
                client.put(path + "/entries", json={"entries": [valid]}).status_code
                == 200
            )
            preview = client.post(path + "/preview")
            assert preview.status_code == 200, preview.json()
            value = preview.json()
            assert json.dumps(
                value["entries"][0]["color"], sort_keys=True
            ) == json.dumps(calculate_color(xyz, ["white"]), sort_keys=True)
            committed = client.post(
                path + "/commit", json={"preview_digest": value["preview_digest"]}
            )
            assert committed.status_code == 200, committed.json()
            assert (
                client.post(
                    path + "/commit", json={"preview_digest": value["preview_digest"]}
                ).json()
                == committed.json()
            )
            assert (
                committed.json()["created"][0]["composition"]
                == value["entries"][0]["color"]["composition"]
            )

            component = uuid4()
            component_code = uuid4().hex
            assert (
                client.post(
                    base, json={"batch_no": str(component), "kind": "component"}
                ).status_code
                == 200
            )
            component_path = f"{base}/{component}"
            assert (
                client.put(
                    component_path + "/entries",
                    json={
                        "entries": [
                            {
                                "component_no": component_code,
                                "name": "Synthetic component",
                                "dimension_refs": {"color": [[code, 1]]},
                                "materials": [
                                    {"specification": {"size": "5mm"}, "unit": "each"}
                                ],
                            }
                        ]
                    },
                ).status_code
                == 200
            )
            component_preview = client.post(component_path + "/preview")
            assert component_preview.status_code == 200, component_preview.json()
            assert (
                client.post(
                    component_path + "/commit",
                    json={"preview_digest": component_preview.json()["preview_digest"]},
                ).status_code
                == 200
            )
            with psycopg.connect(database, user="postgres") as connection:
                assert connection.execute(
                    "SELECT count(*) FROM operations WHERE batch_no=%s AND type='intake.commit'",
                    (str(batch),),
                ).fetchone() == (1,)
                assert connection.execute(
                    "SELECT count(*) FROM media_files WHERE object_path LIKE %s",
                    (f"intake/{batch}/%",),
                ).fetchone() == (1,)
                assert connection.execute(
                    "SELECT samples_xyz FROM material_batch_color_links WHERE material_batch_id=%s",
                    (target,),
                ).fetchone() == (xyz,)
                connection.execute(
                    "UPDATE staff SET version=version+1,status='disabled' WHERE id=%s",
                    (staff_id,),
                )
            assert client.post(path + "/preview").status_code == 401
    finally:
        engine.dispose()
