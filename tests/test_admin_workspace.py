import base64
import hashlib
import json
import os
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import cbor2
import psycopg
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from redis import Redis
from sqlalchemy import create_engine
from test_core_mechanisms import KeyRing, TestMaster

from app.admin import app
from app.admin.auth import SESSION_COOKIE, AdminAuth, AuthConfig, _totp, get_auth
from app.admin.field_access import FIELD_GROUPS, project_fields
from app.admin.search_keys import LookupKeys, classify
from app.admin_system.governance import approval_service
from app.core.crypto import Envelope, WrappedKey
from app.core.emergency import STOP_CACHE_KEY
from app.core.service import Actor, ServiceLayer

ORIGIN = "https://staff.example.test"


@pytest.fixture
def local_admin(database, monkeypatch):
    times = [datetime.now(UTC)]
    auth = AdminAuth(
        AuthConfig(make_conninfo(database, user="role_admin"), ORIGIN, os.urandom(32)),
        clock=lambda: times[0],
    )
    monkeypatch.setitem(app.dependency_overrides, get_auth, lambda: auth)
    with TestClient(
        app, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=("203.0.113.8", 4000)
    ) as client:
        yield auth, times, client


def employee(auth, level="admin"):
    account, password = uuid4().hex, uuid4().hex
    with auth.connect() as connection:
        staff_id = connection.execute(
            "INSERT INTO staff (account, level, status) VALUES (%s, %s, 'active') RETURNING id",
            (account, level),
        ).fetchone()["id"]
    assert auth.setup_password(account, password)
    assert not auth.setup_password(account, uuid4().hex)
    return staff_id, {"account": account, "password": password}


def code(seed, date):
    return {"code": _totp(seed, int(date.timestamp()) // 30)}


def enroll_totp(client, credentials, date):
    response = client.post("/admin/v1/auth/login", json=credentials)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    options = response.json()
    assert options["method"] == "register_totp"
    seed = base64.b32decode(options["setup_key"])
    proof = {"challenge": options["challenge"], "proof": code(seed, date)}
    response = client.post("/admin/v1/auth/verify", json=proof)
    assert response.status_code == 200
    cookie = response.headers.get_list("set-cookie")[0]
    assert all(
        marker in cookie
        for marker in (SESSION_COOKIE, "HttpOnly", "Secure", "SameSite=strict")
    )
    assert client.post("/admin/v1/auth/verify", json=proof).status_code == 401
    return seed


def test_totp_permissions_expiry_and_reauthentication(local_admin):
    auth, times, client = local_admin
    staff_id, credentials = employee(auth)
    code_ref = uuid4().hex
    with auth.connect() as connection:
        connection.execute(
            "INSERT INTO staff_permissions (staff_id, permission_key, effective_at) "
            "VALUES (%s, 'module.products:read', current_timestamp)",
            (staff_id,),
        )
        connection.execute(
            "INSERT INTO products (product_code, attributeless, published) VALUES (%s, true, false)",
            (code_ref,),
        )
        connection.execute(
            "INSERT INTO customers (orfate_customer_id, status) VALUES (%s, 'active')",
            (code_ref,),
        )
    assert client.get("/admin/v1/workspace").status_code == 401
    assert (
        client.post(
            "/admin/v1/auth/login",
            json=credentials,
            headers={"Origin": "https://example.test"},
        ).status_code
        == 403
    )
    seed = enroll_totp(client, credentials, times[0])
    assert (
        client.get("/admin/v1/auth/session").json()["account"] == credentials["account"]
    )
    assert client.get("/admin/v1/workspace").json()["modules"] == ["products"]
    assert client.post("/admin/v1/search", json={"term": code_ref}).json() == [
        {"module": "products", "kind": "product_code", "reference": code_ref},
    ]
    repeated = client.post("/admin/v1/auth/reauth").json()
    assert (
        client.post(
            "/admin/v1/auth/verify",
            json={"challenge": repeated["challenge"], "proof": code(seed, times[0])},
        ).status_code
        == 401
    )
    times[0] += timedelta(seconds=30)
    token = client.post(
        "/admin/v1/auth/verify",
        json={"challenge": repeated["challenge"], "proof": code(seed, times[0])},
    ).json()["reauthentication"]
    raw = client.cookies.get(SESSION_COOKIE)
    current = auth.session(raw)
    assert auth.consume_reauth(current, token)
    assert not auth.consume_reauth(current, token)
    times[0] += timedelta(minutes=29)
    assert client.get("/admin/v1/workspace?passive=true").status_code == 200
    times[0] += timedelta(minutes=1)
    assert client.get("/admin/v1/auth/session").status_code == 401


def encoded(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def test_super_admin_webauthn_registration_assertion_and_revocation(local_admin):
    auth, _times, client = local_admin
    staff_id, credentials = employee(auth, "super_admin")
    login = {**credentials, "preferred": "totp"}
    registration = client.post("/admin/v1/auth/login", json=login).json()
    assert registration["method"] == "register_webauthn"
    assert "setup_key" not in registration

    private_key = ec.generate_private_key(ec.SECP256R1())
    public = private_key.public_key().public_numbers()
    cose_key = cbor2.dumps(
        {
            1: 2,
            3: -7,
            -1: 1,
            -2: public.x.to_bytes(32, "big"),
            -3: public.y.to_bytes(32, "big"),
        }
    )
    credential = os.urandom(32)
    authenticator = hashlib.sha256(auth.config.rp_id.encode()).digest()
    registration_data = (
        authenticator
        + b"\x45"
        + bytes(4)
        + bytes(16)
        + len(credential).to_bytes(2, "big")
        + credential
        + cose_key
    )
    proof = {
        "id": encoded(credential),
        "rawId": encoded(credential),
        "type": "public-key",
    }

    def client_data(operation, challenge):
        return json.dumps(
            {
                "type": operation,
                "challenge": challenge["options"]["challenge"],
                "origin": ORIGIN,
            }
        ).encode()

    attestation = cbor2.dumps(
        {"fmt": "none", "authData": registration_data, "attStmt": {}}
    )
    response = client.post(
        "/admin/v1/auth/verify",
        json={
            "challenge": registration["challenge"],
            "proof": proof
            | {
                "response": {
                    "clientDataJSON": encoded(
                        client_data("webauthn.create", registration)
                    ),
                    "attestationObject": encoded(attestation),
                }
            },
        },
    )
    assert response.status_code == 200, response.json()
    assert client.get("/admin/v1/workspace").json()["can_stop"]
    assert client.post("/admin/v1/auth/logout").status_code == 200
    assert client.get("/admin/v1/auth/session").status_code == 401

    authentication = client.post("/admin/v1/auth/login", json=login).json()
    assert authentication["method"] == "webauthn"
    client_json = client_data("webauthn.get", authentication)
    auth_data = authenticator + b"\x05" + (1).to_bytes(4, "big")
    signature = private_key.sign(
        auth_data + hashlib.sha256(client_json).digest(), ec.ECDSA(hashes.SHA256())
    )
    response = client.post(
        "/admin/v1/auth/verify",
        json={
            "challenge": authentication["challenge"],
            "proof": proof
            | {
                "response": {
                    "clientDataJSON": encoded(client_json),
                    "authenticatorData": encoded(auth_data),
                    "signature": encoded(signature),
                }
            },
        },
    )
    assert response.status_code == 200, response.json()
    with auth.connect() as connection:
        connection.execute(
            "UPDATE staff SET status='frozen', version=version+1 WHERE id=%s",
            (staff_id,),
        )
    assert client.get("/admin/v1/auth/session").status_code == 401


def test_failed_logins_alert_and_session_absolute_limit(local_admin):
    auth, times, client = local_admin
    staff_id, credentials = employee(auth)
    for _ in range(5):
        assert (
            client.post(
                "/admin/v1/auth/login", json=credentials | {"password": uuid4().hex}
            ).status_code
            == 401
        )
    assert client.post("/admin/v1/auth/login", json=credentials).status_code == 401
    with auth.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) AS n FROM alerts WHERE type='login_failures' AND content LIKE %s",
                (f"Staff account {staff_id} %",),
            ).fetchone()["n"]
            == 1
        )
    times[0] += timedelta(minutes=1)
    enroll_totp(client, credentials, times[0])
    for _ in range(16):
        times[0] += timedelta(minutes=29, seconds=59)
        assert client.get("/admin/v1/auth/session").status_code == 200
    times[0] += timedelta(seconds=16)
    assert client.get("/admin/v1/auth/session").status_code == 401


def test_undo_and_emergency_stop_require_fresh_factor(local_admin, monkeypatch):
    port = os.environ.get("ORFATE_TEST_REDIS_PORT")
    if not port:
        pytest.skip("Emergency stop requires a disposable Redis instance")
    auth, times, client = local_admin
    staff_id, credentials = employee(auth)
    engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    master = TestMaster()
    service = ServiceLayer.from_database(
        engine, Envelope(master, KeyRing(master)), {"alerts", "settings", "staff"}
    )
    monkeypatch.setattr(app.state, "admin_service", service, raising=False)
    broker = f"redis://127.0.0.1:{int(port)}/15"
    monkeypatch.setenv("ORFATE_CELERY_BROKER_URL", broker)
    actor = Actor("staff", staff_id)
    seed = enroll_totp(client, credentials, times[0])

    def receipt():
        options = client.post("/admin/v1/auth/reauth").json()
        times[0] += timedelta(seconds=30)
        return client.post(
            "/admin/v1/auth/verify",
            json={
                "challenge": options["challenge"],
                "proof": code(seed, times[0]),
            },
        ).json()["reauthentication"]

    try:
        with service.transaction(actor, "test.admin-alert") as unit:
            alert = unit.create(
                service.tables["alerts"],
                {
                    "type": "test",
                    "severity": "info",
                    "content": "Test alert",
                    "status": "open",
                },
            )
            path = f"/admin/v1/operations/{unit.operation_no}"
        assert client.get(path).json()["reversible"]
        assert (
            client.post(
                f"{path}/undo",
                json={"reason": "Test undo", "reauthentication": "a" * 43},
            ).status_code
            == 403
        )
        request = {"reason": "Test undo", "reauthentication": receipt()}
        assert client.post(f"{path}/undo", json=request).json() == {"undone": True}
        assert not client.get(path).json()["reversible"]
        with auth.connect() as connection:
            assert connection.execute(
                "SELECT deleted_at FROM alerts WHERE id=%s", (alert["id"],)
            ).fetchone()["deleted_at"]

        stop_path = "/admin/v1/emergency-stop"
        assert client.post(stop_path, json=request).status_code == 403
        with auth.connect() as connection:
            connection.execute(
                "INSERT INTO staff_permissions (staff_id, permission_key, effective_at) "
                "VALUES (%s, 'system.emergency_stop', current_timestamp)",
                (staff_id,),
            )
        assert client.post(stop_path, json=request).status_code == 403
        response = client.post(
            stop_path, json={"reason": "Test stop", "reauthentication": receipt()}
        )
        assert response.json() == {"stopped": True, "cache_synced": True}
        assert client.get("/admin/v1/workspace").json()["stopped"]
        with Redis.from_url(broker) as cache:
            assert cache.get(STOP_CACHE_KEY) == b"1"
    finally:
        with psycopg.connect(
            make_conninfo(auth.config.database_url, user="postgres")
        ) as connection:
            connection.execute(
                "DELETE FROM settings WHERE setting_key='emergency_stop'"
            )
        engine.dispose()


def test_sensitive_search_requires_field_access_and_hides_raw_values(
    local_admin, monkeypatch
):
    auth, times, client = local_admin
    staff_id, credentials = employee(auth)
    master = TestMaster()
    lookup = LookupKeys(master, WrappedKey.generate(master, uuid4(), "hash"))
    monkeypatch.setattr(app.state, "admin_lookup", lookup, raising=False)
    email = f"{uuid4().hex}@example.test"
    reference = uuid4().hex
    piece_code = "EVH0-5PBN-EEQ2"
    assert classify("evho 5pbn eeq2") == ("piece_code", piece_code)

    with auth.connect() as connection:
        connection.execute(
            "INSERT INTO customers (orfate_customer_id, email_hash, status) VALUES (%s, %s, 'active')",
            (reference, lookup.digest("email", email)),
        )
        product = connection.execute(
            "INSERT INTO products (product_code, attributeless, published) VALUES (%s, true, false) RETURNING id",
            (reference,),
        ).fetchone()["id"]
        batch = connection.execute(
            "INSERT INTO product_batches (batch_no, product_id, quantity, stocked_at) VALUES (%s, %s, 1, now()) RETURNING id",
            (reference, product),
        ).fetchone()["id"]
        piece = connection.execute(
            "INSERT INTO pieces (piece_no, product_id, product_batch_id, status) VALUES (%s, %s, %s, 'available') RETURNING id",
            (reference, product, batch),
        ).fetchone()["id"]
        card = connection.execute(
            "INSERT INTO piece_cards (piece_id, code_hash, code_enc, status, bound_at) VALUES (%s, %s, %s, 'active', now()) RETURNING id",
            (piece, lookup.digest("piece_code", piece_code), os.urandom(48)),
        ).fetchone()["id"]
        connection.execute(
            "UPDATE pieces SET current_card_id=%s, version=version+1, updated_at=now() WHERE id=%s",
            (card, piece),
        )
        connection.execute(
            "INSERT INTO staff_permissions (staff_id, permission_key, effective_at) "
            "VALUES (%s, 'module.customers:read', now()), (%s, 'module.pieces:read', now())",
            (staff_id, staff_id),
        )
    enroll_totp(client, credentials, times[0])
    assert client.post("/admin/v1/search", json={"term": email}).json() == []
    with auth.connect() as connection:
        connection.execute(
            "INSERT INTO staff_permissions (staff_id, permission_key, effective_at) VALUES (%s, 'field.contact', now())",
            (staff_id,),
        )
    assert client.post("/admin/v1/search", json={"term": email.upper()}).json() == [
        {"module": "customers", "kind": "email", "reference": reference}
    ]
    with psycopg.connect(
        make_conninfo(auth.config.database_url, user="postgres")
    ) as connection:
        audit = connection.execute(
            "SELECT action, object_ref FROM access_log WHERE staff_id=%s",
            (staff_id,),
        ).fetchall()
    assert audit == [("customer.contact.search", reference)]
    assert client.post("/admin/v1/search", json={"term": piece_code}).json() == [
        {"module": "pieces", "kind": "piece_code", "valid": True}
    ]
    with auth.connect() as connection:
        connection.execute(
            "UPDATE piece_cards SET status='revoked', version=version+1, updated_at=now() WHERE id=%s",
            (card,),
        )
    assert client.post("/admin/v1/search", json={"term": piece_code}).json() == [
        {"module": "pieces", "kind": "piece_code", "valid": False}
    ]


def test_field_groups_are_dropped_without_permissions_and_birth_remains_masked():
    values = {name: "private" for group in FIELD_GROUPS.values() for name in group}
    values.update({"id": 2, "email_enc": b"dummy"})
    assert project_fields(values, fields=values, granted=set()) == {"id": 2}
    for permission, fields in FIELD_GROUPS.items():
        if permission == "field.birth":
            continue
        assert set(
            project_fields(values, fields=values, granted={permission})
        ) == fields | {"id"}
    assert project_fields(
        values,
        fields=values,
        granted={"field.birth"},
        masked_birth={"birth_date": "****-03-01"},
    ) == {"id": 2, "birth_date": "****-03-01"}


def test_governance_two_person_rule_and_freeze_lifecycle(local_admin, monkeypatch):
    port = os.environ.get("ORFATE_TEST_REDIS_PORT")
    if not port:
        pytest.skip("Approval integration requires PostgreSQL and Redis")
    auth, times, client = local_admin
    names = {"actions_placeholder"}
    names = {
        "staff",
        "settings",
        "alerts",
        "approvals",
        "approval_rules",
        "staff_permissions",
        "permission_templates",
    }
    master = TestMaster()
    cipher = Envelope(master, KeyRing(master))
    admin_engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    worker_engine = create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(auth.config.database_url, user="role_worker"),
    )
    service = ServiceLayer.from_database(admin_engine, cipher, names)
    service.clock = auth.clock
    worker = ServiceLayer.from_database(worker_engine, cipher, names)
    worker.clock = auth.clock
    monkeypatch.setattr(app.state, "admin_service", service, raising=False)
    broker = f"redis://127.0.0.1:{int(port)}/14"
    monkeypatch.setenv("ORFATE_CELERY_BROKER_URL", broker)
    owner, _ = employee(auth, "super_admin")
    reviewer, _ = employee(auth, "super_admin")
    subject, _ = employee(auth, "super_admin")
    clerk, _ = employee(auth, "employee")

    def signed_in(staff_id, hardware=False):
        raw, ticket = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO admin_sessions (
                    token_hash, staff_id, staff_version, authenticated_at, last_seen_at,
                    reauth_hash, reauth_until, reauth_hardware
                )
                SELECT %s,id,version,%s,%s,%s,%s,%s FROM staff WHERE id=%s
            """,
                (
                    hashlib.sha256(raw.encode()).digest(),
                    times[0],
                    times[0],
                    hashlib.sha256(ticket.encode()).digest(),
                    times[0] + timedelta(minutes=3),
                    hardware,
                    staff_id,
                ),
            )
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE, raw)
        return raw, {
            "reason": "Synthetic local approval test",
            "reauthentication": ticket,
        }

    prefix = "/admin/v1/governance"
    try:
        _, _body = signed_in(clerk)
        assert client.get(prefix + "/audit").status_code == 403
        assert client.get(prefix + "/accounts").status_code == 403
        assert client.get(prefix + "/approvals?scope=all").status_code == 403
        _, body = signed_in(owner)
        assert client.get(prefix + "/templates").status_code == 200
        scheduled = times[0] + timedelta(minutes=12)
        proposal = client.post(
            prefix + "/approvals",
            json=body
            | {
                "action": "approval_rule.update",
                "scheduled_at": scheduled.isoformat(),
                "rule": {"action": "test.governance", "mode": "two_person"},
            },
        )
        assert proposal.status_code == 200, proposal.json()
        approval_id = proposal.json()["id"]
        _, body = signed_in(owner)
        assert (
            client.post(
                f"{prefix}/approvals/{approval_id}/approve", json=body
            ).status_code
            == 403
        )
        _, body = signed_in(reviewer)
        review = client.get(prefix + "/approvals?scope=review").json()
        assert any(
            row["id"] == approval_id and row["actions"] == ["approve"] for row in review
        )
        approved = client.post(f"{prefix}/approvals/{approval_id}/approve", json=body)
        assert approved.status_code == 200, approved.json()
        _, body = signed_in(subject)
        reject = client.post(f"{prefix}/approvals/{approval_id}/expedite", json=body)
        assert reject.json()["error"]["code"] == "hardware_required"
        with Redis.from_url(broker) as redis:
            runner = approval_service(worker, redis)
            runner.run_jobs()
            times[0] += timedelta(minutes=10)
            runner.run_jobs()
            with auth.connect() as connection:
                assert (
                    connection.execute(
                        "SELECT id FROM approval_rules WHERE operation_key='test.governance'"
                    ).fetchone()
                    is None
                )
            times[0] = scheduled
            runner.run_jobs()
        assert any(
            rule["operation_key"] == "test.governance"
            for rule in client.get(prefix + "/rules").json()["rules"]
        )

        _, body = signed_in(owner)
        template = next(
            item
            for item in client.get(prefix + "/templates").json()
            if item["name"] == "采购"
        )
        created = client.post(
            prefix + "/accounts",
            json=body
            | {
                "account": "b3-" + uuid4().hex,
                "level": "employee",
                "department": "Procurement",
                "supervisor_id": owner,
                "template_id": template["id"],
            },
        )
        assert created.status_code == 200, created.json()
        new_staff = created.json()["id"]
        path = f"{prefix}/accounts/{new_staff}/permissions"
        assert {
            item["permission_key"] for item in client.get(path).json()["grants"]
        } == {
            "module.procurement:read",
            "module.inventory:read",
        }
        _, body = signed_in(owner)
        assert client.post(
            path, json=body | {"key": "module.procurement:read", "revoke": True}
        ).json()["changed"]
        assert {
            item["permission_key"] for item in client.get(path).json()["grants"]
        } == {"module.inventory:read"}
        _, body = signed_in(owner)
        grant = client.post(path, json=body | {"key": "field.birth"})
        assert grant.status_code == 200, grant.json()
        _, body = signed_in(reviewer)
        assert (
            client.post(
                f"{prefix}/approvals/{grant.json()['approval_id']}/approve", json=body
            ).status_code
            == 200
        )
        assert {
            item["permission_key"] for item in client.get(path).json()["grants"]
        } == {"module.inventory:read"}
        times[0] += timedelta(minutes=10)
        with Redis.from_url(broker) as redis:
            approval_service(worker, redis).run_jobs()
        assert {
            item["permission_key"] for item in client.get(path).json()["grants"]
        } == {
            "module.inventory:read",
            "field.birth",
        }

        subject_cookie, _ = signed_in(subject)
        _, body = signed_in(owner)
        freeze = client.post(
            prefix + "/approvals",
            json=body | {"action": "staff.freeze", "target_id": subject},
        )
        assert freeze.status_code == 200, freeze.json()
        freeze_id = freeze.json()["id"]
        _, body = signed_in(subject)
        assert (
            client.post(
                f"{prefix}/approvals/{freeze_id}/approve", json=body
            ).status_code
            == 403
        )
        _, body = signed_in(reviewer)
        frozen = client.post(f"{prefix}/approvals/{freeze_id}/approve", json=body)
        assert frozen.json()["status"] == "executed", frozen.json()
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE, subject_cookie)
        assert client.get("/admin/v1/auth/session").status_code == 401
    finally:
        admin_engine.dispose()
        worker_engine.dispose()
