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
from psycopg.types.json import Jsonb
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
    with auth.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) AS n FROM admin_trace_events WHERE actor_id=%s AND action='auth.login' AND result='rejected'",
                (staff_id,),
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
        operation_no = path.rsplit("/", 1)[-1]
        recent = [
            row
            for row in client.get("/admin/v1/workspace").json()["operations"]
            if row["operation_no"] == operation_no
        ]
        assert (
            len(recent) == 1
            and recent[0]["status"] == "undone"
            and not recent[0]["reversible"]
        )
        original_cookie = client.cookies.get(SESSION_COOKIE)
        auditor, _ = employee(auth, "super_admin")
        audit_token = secrets.token_urlsafe(32)
        with auth.connect() as connection:
            connection.execute(
                """INSERT INTO admin_sessions(token_hash,staff_id,staff_version,authenticated_at,last_seen_at)
                SELECT %s,id,version,%s,%s FROM staff WHERE id=%s""",
                (
                    hashlib.sha256(audit_token.encode()).digest(),
                    times[0],
                    times[0],
                    auditor,
                ),
            )
        client.cookies.set(SESSION_COOKIE, audit_token)
        audit = client.get("/admin/v1/governance/audit", params={"kind": "operations"})
        assert audit.status_code == 200, audit.json()
        assert [
            row["status"] for row in audit.json() if row["operation_no"] == operation_no
        ] == ["undone"]
        client.cookies.set(SESSION_COOKIE, original_cookie)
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
        with auth.connect() as connection:
            actions = {
                row["action"]
                for row in connection.execute(
                    "SELECT action FROM admin_trace_events WHERE actor_id=%s",
                    (staff_id,),
                )
            }
            assert {"emergency_stop", "undo", "auth.reauth.consume"} <= actions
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
    with auth.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) AS n FROM admin_trace_events WHERE actor_id=%s AND action='customer.contact.search'",
                (staff_id,),
            ).fetchone()["n"]
            == 1
        )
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


def test_super_admin_receives_operational_field_groups_only():
    class StubConnection:
        def execute(self, _sql, _params):
            return []

    from app.admin import workspace

    super_grants = workspace.permissions(
        StubConnection(), {"id": 1, "level": "super_admin"}
    )
    assert {"field.supplier", "field.cost", "field.margin"} <= super_grants
    assert "field.birth" not in super_grants
    assert "field.contact" not in super_grants
    staff_grants = workspace.permissions(StubConnection(), {"id": 2, "level": "staff"})
    assert staff_grants == set()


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

        # Rejection uses the same reviewer authorization; pending withdrawal is applicant-only.
        _, body = signed_in(owner)
        pending = client.post(
            prefix + "/approvals",
            json=body
            | {
                "action": "approval_rule.update",
                "rule": {"action": "test.trace.reject", "mode": "two_person"},
            },
        )
        assert pending.status_code == 200, pending.json()
        rejected_id = pending.json()["id"]
        _, body = signed_in(owner)
        assert (
            client.post(
                f"{prefix}/approvals/{rejected_id}/reject", json=body
            ).status_code
            == 403
        )
        _, body = signed_in(reviewer)
        rejected = client.post(f"{prefix}/approvals/{rejected_id}/reject", json=body)
        assert rejected.json()["status"] == "rejected", rejected.json()
        _, body = signed_in(owner)
        pending = client.post(
            prefix + "/approvals",
            json=body
            | {
                "action": "approval_rule.update",
                "rule": {"action": "test.trace.withdraw", "mode": "two_person"},
            },
        )
        assert pending.status_code == 200, pending.json()
        withdrawn_id = pending.json()["id"]
        for non_owner in (reviewer, subject):
            _, body = signed_in(non_owner)
            for _ in range(2):
                _, body = signed_in(non_owner)
                assert (
                    client.post(
                        f"{prefix}/approvals/{withdrawn_id}/cancel", json=body
                    ).status_code
                    == 403
                )
            with auth.connect() as connection:
                assert (
                    connection.execute(
                        "SELECT status FROM approvals WHERE id=%s", (withdrawn_id,)
                    ).fetchone()["status"]
                    == "pending"
                )
                assert (
                    connection.execute(
                        "SELECT count(*) AS n FROM admin_trace_events WHERE actor_id=%s AND action='admin.attempt.decide' AND result_code='http_403' AND occurred_at>now()-interval '1 minute'",
                        (non_owner,),
                    ).fetchone()["n"]
                    == 1
                )
        _, body = signed_in(reviewer)
        declined = client.post(f"{prefix}/approvals/{withdrawn_id}/reject", json=body)
        assert declined.json()["status"] == "rejected"
        with auth.connect() as connection:
            assert (
                connection.execute(
                    "SELECT count(*) AS n FROM admin_trace_events e JOIN trace_event_documents d ON d.event_id=e.id WHERE e.actor_id=%s AND e.action='approval.reject' AND d.document_type='approval' AND d.document_ref=%s",
                    (reviewer, str(withdrawn_id)),
                ).fetchone()["n"]
                == 1
            )
        _, body = signed_in(owner)
        pending = client.post(
            prefix + "/approvals",
            json=body
            | {
                "action": "approval_rule.update",
                "rule": {"action": "test.trace.withdraw_again", "mode": "two_person"},
            },
        )
        assert pending.status_code == 200, pending.json()
        withdrawn_id = pending.json()["id"]
        _, body = signed_in(owner)
        withdrawn = client.post(f"{prefix}/approvals/{withdrawn_id}/cancel", json=body)
        assert withdrawn.json()["status"] == "cancelled", withdrawn.json()
        with auth.connect() as connection:
            for number, action, result in [
                (rejected_id, "approval.reject", "rejected"),
                (withdrawn_id, "approval.cancel", "abandoned"),
            ]:
                assert (
                    connection.execute(
                        """SELECT count(*) AS n FROM admin_trace_events e JOIN trace_event_documents d ON e.id=d.event_id
                    WHERE d.document_type='approval' AND d.document_ref=%s AND e.action=%s AND e.result=%s""",
                        (str(number), action, result),
                    ).fetchone()["n"]
                    == 1
                )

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


def test_library_procurement_receipt_and_spot_check(local_admin, monkeypatch):
    auth, times, client = local_admin
    owner, _credentials = employee(auth, "super_admin")
    reader, reader_credentials = employee(auth)
    engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    master = TestMaster()
    keys = KeyRing(master)
    keys.rotate(master, "supplier_contact")
    names = {
        "staff",
        "staff_permissions",
        "settings",
        "suppliers",
        "purchase_orders",
        "purchase_order_lines",
        "purchase_receipts",
        "stock_movements",
        "components",
        "materials",
        "material_batches",
        "material_stock",
        "swatches",
        "tags",
        "tag_versions",
        "presets",
        "preset_versions",
        "products",
        "variants",
        "product_batches",
    }
    service = ServiceLayer.from_database(engine, Envelope(master, keys), names)
    monkeypatch.setattr(app.state, "admin_service", service, raising=False)
    marker = uuid4().hex
    composition = {"wood": 100, "fire": 0, "earth": 0, "metal": 0, "water": 0}
    xyz = [19.01, 20.0, 21.78]
    prefix = "/admin/v1"
    try:
        with psycopg.connect(
            make_conninfo(auth.config.database_url, user="postgres")
        ) as fixture_connection:
            swatch = fixture_connection.execute(
                """
                INSERT INTO swatches (swatch_no, samples_xyz, composition) VALUES (%s,%s,%s) RETURNING id
            """,
                (marker, Jsonb([xyz]), Jsonb(composition)),
            ).fetchone()[0]
        with auth.connect() as connection:
            product = connection.execute(
                """
                INSERT INTO products (product_code, attributeless, published) VALUES (%s,true,false) RETURNING id
            """,
                (marker,),
            ).fetchone()["id"]
            variant = connection.execute(
                """
                INSERT INTO variants (product_id, sku, price_minor, currency, available_quantity)
                VALUES (%s,%s,500,'USD',2) RETURNING id
            """,
                (product, marker),
            ).fetchone()["id"]
            for staff_id, permissions in (
                (owner, ("field.cost", "field.supplier")),
                (reader, ("module.library:read", "module.procurement:read")),
            ):
                for permission in permissions:
                    connection.execute(
                        """
                        INSERT INTO staff_permissions (staff_id,permission_key,effective_at) VALUES (%s,%s,now())
                    """,
                        (staff_id, permission),
                    )

        raw = secrets.token_urlsafe(32)
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO admin_sessions (token_hash, staff_id, staff_version, authenticated_at, last_seen_at)
                SELECT %s,id,version,%s,%s FROM staff WHERE id=%s
            """,
                (hashlib.sha256(raw.encode()).digest(), times[0], times[0], owner),
            )
        client.cookies.set(SESSION_COOKIE, raw)

        def change(path, data, status=200):
            ticket = secrets.token_urlsafe(32)
            with auth.connect() as connection:
                connection.execute(
                    """
                    UPDATE admin_sessions SET reauth_hash=%s, reauth_until=%s WHERE token_hash=%s
                """,
                    (
                        hashlib.sha256(ticket.encode()).digest(),
                        times[0] + timedelta(minutes=2),
                        hashlib.sha256(raw.encode()).digest(),
                    ),
                )
            response = client.post(
                prefix + path,
                json=data
                | {
                    "reason": "Synthetic procurement verification",
                    "reauthentication": ticket,
                },
            )
            assert response.status_code == status, response.json()
            return response.json()

        tag = change(
            "/library/tags",
            {"dimension": "material", "name": marker, "composition": composition},
        )
        component = change(
            "/library/components",
            {
                "name": marker,
                "dimension_refs": {"material": [{"ref": str(tag["id"]), "weight": 1}]},
            },
        )
        assert component["composition"]["材质"] == composition
        component_no = next(
            item["component_no"]
            for item in client.get(prefix + "/library/components").json()
            if item["id"] == component["id"]
        )
        material = change(
            "/library/materials",
            {
                "component_id": component["id"],
                "specification": {"size": "5mm"},
                "unit": "件",
                "warning_quantity": 4,
            },
        )
        preset = change(
            "/library/presets",
            {
                "name": marker,
                "slots": [{"slot": "main", "share": 100, "dims": {"material": 100}}],
            },
        )
        assert preset["revision"] == 1
        with auth.connect() as connection:
            connection.execute(
                """
                INSERT INTO product_compositions (product_id, wood, fire, earth, metal, water, structure, references_version, code_version, computed_at)
                VALUES (%s,100,0,0,0,0,%s,%s,'test',now())
            """,
                (
                    product,
                    Jsonb({"parts": [{"component": component_no}]}),
                    Jsonb([{"kind": "tag", "ref": str(tag["id"]), "revision": 1}]),
                ),
            )
        impact_url = prefix + f"/library/tags/{tag['id']}/impacts"
        assert not client.get(impact_url).json()[0]["stale"]
        change(
            f"/library/tags/{tag['id']}",
            {
                "dimension": "material",
                "name": marker,
                "composition": composition | {"wood": 0, "fire": 100},
                "version": tag["version"],
            },
        )
        assert client.get(impact_url).json()[0]["stale"]
        assert (
            len(client.get(prefix + f"/library/history/tags/{tag['id']}").json()) == 2
        )
        assert any(
            item["id"] == component["id"]
            for item in client.get(
                prefix + "/library/components?dimension=material&element=fire"
            ).json()
        )

        supplier = change(
            "/procurement/suppliers",
            {"name": marker, "contact": f"{marker}@example.test"},
        )
        assert (
            client.get(prefix + f"/procurement/suppliers/{supplier['id']}")
            .json()["contact"]
            .endswith("@example.test")
        )
        order = change(
            "/procurement/orders",
            {
                "supplier_id": supplier["id"],
                "lines": [
                    {
                        "material_id": material["id"],
                        "quantity": 6,
                        "unit_price_minor": 121,
                        "currency": "USD",
                    },
                    {
                        "variant_id": variant,
                        "quantity": 3,
                        "unit_price_minor": 241,
                        "currency": "USD",
                    },
                ],
            },
        )
        order_url = f"/procurement/orders/{order['id']}"
        detail = client.get(prefix + order_url).json()
        change(
            order_url + "/status", {"status": "ordered", "version": detail["version"]}
        )
        material_line, product_line = detail["lines"]
        receipt_url = order_url + f"/lines/{material_line['id']}/receive"
        first = {
            "receipt_key": str(uuid4()),
            "quantity": 2,
            "location": "sample",
            "inspection": "passed",
            "color_status": "linked",
            "swatch_id": swatch,
        }
        result = change(receipt_url, first)
        assert result["status"] == "partial"
        assert change(receipt_url, first) == result
        change(receipt_url, first | {"quantity": 1}, 409)
        change(receipt_url, first | {"receipt_key": str(uuid4()), "quantity": 5}, 409)
        change(
            receipt_url,
            first
            | {"receipt_key": str(uuid4()), "quantity": 4, "location": "production"},
        )
        complete = change(
            order_url + f"/lines/{product_line['id']}/receive",
            {
                "receipt_key": str(uuid4()),
                "quantity": 3,
                "location": "production",
                "inspection": "passed",
            },
        )
        assert complete["status"] == "received"
        batches = client.get(
            prefix + f"/library/materials/{material['id']}/batches"
        ).json()
        assert len(batches) == 2 and all(
            row["unit_cost_minor"] == 121 for row in batches
        )
        batch_id = batches[0]["id"]
        settings = change(
            "/library/spot-check/settings", {"threshold": 6, "reminder_days": 1}
        )
        assert settings == {"threshold": 6, "reminder_days": 1}
        with auth.connect() as connection:
            connection.execute(
                """
                UPDATE swatches SET deleted_at=now(), deleted_by=%s, updated_at=now(), version=version+1
                WHERE id=%s
            """,
                (owner, swatch),
            )
            connection.execute(
                """
                UPDATE material_batches SET spot_checked_at=now()-interval '2 days' WHERE id=%s
            """,
                (batch_id,),
            )
        assert any(
            item["id"] == batch_id
            for item in client.get(prefix + "/workspace").json()["spot_check_due"]
        )
        assert change(
            f"/library/batches/{batch_id}/spot-check",
            {
                "version": batches[0]["version"],
                "samples_xyz": [xyz],
            },
        )["max_delta_e"] == pytest.approx(0)
        assert not any(
            item["id"] == batch_id
            for item in client.get(prefix + "/workspace").json()["spot_check_due"]
        )
        assert not any(
            item["id"] == material["id"]
            for item in client.get(prefix + "/workspace").json()["low_stock"]
        )
        with psycopg.connect(
            make_conninfo(auth.config.database_url, user="postgres")
        ) as connection:
            assert connection.execute(
                "SELECT available_quantity FROM variants WHERE id=%s", (variant,)
            ).fetchone() == (5,)
            assert connection.execute(
                "SELECT production_cost_minor FROM product_batches WHERE variant_id=%s",
                (variant,),
            ).fetchone() == (241,)
            assert connection.execute(
                "SELECT quantity_delta, shopify_sync_status FROM stock_movements WHERE variant_id=%s",
                (variant,),
            ).fetchone() == (3, "pending")
            assert connection.execute(
                "SELECT samples_xyz FROM swatches WHERE id=%s", (swatch,)
            ).fetchone() == ([xyz],)

        client.cookies.clear()
        enroll_totp(client, reader_credentials, times[0])
        visible = client.get(prefix + order_url).json()
        assert (
            "supplier_id" not in visible
            and "unit_price_minor" not in visible["lines"][0]
        )
        assert (
            client.get(prefix + f"/procurement/suppliers/{supplier['id']}").status_code
            == 403
        )
        projected = client.get(
            prefix + f"/library/materials/{material['id']}/batches"
        ).json()[0]
        assert "unit_cost_minor" not in projected and "supplier_id" not in projected
    finally:
        engine.dispose()


def test_ai_copy_versions_and_single_retry(local_admin, database, monkeypatch):
    auth, times, client = local_admin
    staff_id, credentials = employee(auth)
    engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    master = TestMaster()
    service = ServiceLayer.from_database(
        engine,
        Envelope(master, KeyRing(master)),
        {"ai_copy_versions", "reading_texts", "staff", "staff_permissions"},
    )
    monkeypatch.setattr(app.state, "admin_service", service, raising=False)
    seed = enroll_totp(client, credentials, times[0])
    path = "/admin/v1/system/reading-ai"
    assert client.get(path).status_code == 403
    with auth.connect() as connection:
        connection.execute(
            "INSERT INTO staff_permissions (staff_id,permission_key,effective_at) VALUES (%s,'module.system:write',CURRENT_TIMESTAMP)",
            (staff_id,),
        )
    versions = client.get(path).json()["versions"]
    active = next(version for version in versions if version["active"])

    def action(route, content):
        challenge = client.post("/admin/v1/auth/reauth").json()["challenge"]
        times[0] += timedelta(seconds=30)
        proof = client.post(
            "/admin/v1/auth/verify",
            json={"challenge": challenge, "proof": code(seed, times[0])},
        )
        assert proof.status_code == 200
        return client.post(
            path + route,
            json={
                **content,
                "reason": "Integration check of copy control",
                "reauthentication": proof.json()["reauthentication"],
            },
        )

    try:
        values = {
            "provider": "fallback",
            "model": "fallback-local-test",
            "prompt": "Use only the approved fields.",
            "fallback_copy": active["fallback_copy"],
        }
        assert (
            client.post(
                path + "/versions",
                json={**values, "reason": "test", "reauthentication": "a" * 43},
            ).status_code
            == 403
        )
        created = action("/versions", values)
        assert created.status_code == 200, created.json()
        version = created.json()["id"]
        selected = action(
            f"/versions/{version}/activate", {"expected_active_id": active["id"]}
        )
        assert selected.status_code == 200, selected.json()
        assert (
            action(
                f"/versions/{active['id']}/activate",
                {"expected_active_id": active["id"]},
            ).status_code
            == 409
        )
        assert (
            action(
                f"/versions/{active['id']}/activate", {"expected_active_id": version}
            ).status_code
            == 200
        )
        with psycopg.connect(database, user="postgres") as connection:
            _, public_id = connection.execute("""
                INSERT INTO readings (engine_version,computed_at,when_utc,result_enc,mode,no_recommendation,is_current)
                VALUES ('test',now(),now(),decode('00','hex'),'exact',false,true) RETURNING id,public_id
            """).fetchone()
            connection.execute(
                """
                INSERT INTO reading_texts (reading_id,status,body,copy_version_id,inputs_enc,fallback_body,deadline_at)
                SELECT id,'fallback','Prepared copy',%s,decode('00','hex'),'Prepared copy',now()
                FROM readings WHERE public_id=%s
            """,
                (active["id"], public_id),
            )
        monkeypatch.setenv("ORFATE_LOCAL_AI_ENABLED", "true")
        nudged = []
        monkeypatch.setattr("app.admin.ai_routes.kick", lambda: nudged.append(True))
        route = f"/readings/{public_id}/retry"
        retry = action(route, {})
        assert retry.status_code == 200, retry.json()
        assert nudged == [True]
        with psycopg.connect(database, user="postgres") as connection:
            state = connection.execute(
                """
                UPDATE reading_texts SET status='fallback' WHERE reading_id=(SELECT id FROM readings WHERE public_id=%s)
                RETURNING retry_used,generation
            """,
                (public_id,),
            ).fetchone()
            assert state == (True, 2)
            assert (
                connection.execute(
                    """
                SELECT count(*) FROM change_history WHERE table_name='ai_copy_versions' AND actor_id=%s
            """,
                    (staff_id,),
                ).fetchone()[0]
                >= 8
            )
        assert action(route, {}).status_code == 409
    finally:
        # Restore the seed storefront copy for the other integration tests.
        with psycopg.connect(database, user="postgres") as connection:
            connection.execute(
                "UPDATE ai_copy_versions SET active=false WHERE active AND id<>%s",
                (active["id"],),
            )
            connection.execute(
                "UPDATE ai_copy_versions SET active=true WHERE id=%s", (active["id"],)
            )
        engine.dispose()


def test_wo11_trace_permissions_pagination_and_authenticated_context(
    local_admin, database
):
    from app.core.trace import append_event

    auth, times, client = local_admin
    staff_id, credentials = employee(auth)
    with auth.connect() as connection:
        connection.execute(
            "INSERT INTO staff_permissions (staff_id,permission_key,effective_at) VALUES (%s,'module.inventory:read',now())",
            (staff_id,),
        )
    enroll_totp(client, credentials, times[0])
    with auth.connect() as db:
        material = 987654321
        history = db.execute(
            """INSERT INTO change_history(occurred_at,actor_type,actor_id,table_name,record_id,field_name,old_value,new_value,operation_no)
            VALUES (now(),'staff',%s,'material_batches',%s,'unit_cost_minor',%s,%s,%s) RETURNING id""",
            (staff_id, material, Jsonb(123), Jsonb(456), uuid4().hex),
        ).fetchone()["id"]
        append_event(
            db,
            "staff",
            staff_id,
            "inventory.fixture",
            objects=[("material_batches", material, "unit_cost_minor", history)],
        )
        append_event(
            db,
            "staff",
            staff_id,
            "inventory.fixture",
            objects=[("material_batches", material, None, None)],
        )
        forbidden = uuid4().hex
        append_event(
            db,
            "staff",
            staff_id,
            "inventory.fixture",
            objects=[
                ("material_batches", material, None, None),
                ("customers", 1, None, None),
            ],
            documents=[("operation", forbidden)],
        )
    query = f"/admin/v1/trace?object_type=material_batches&object_id={material}&limit=1"
    response = client.get(query)
    assert response.status_code == 200, response.json()
    first = response.json()
    assert len(first["items"]) == 1 and first["next"]
    second_response = client.get(
        "/admin/v1/trace",
        params={
            "object_type": "material_batches",
            "object_id": material,
            "limit": 1,
            **first["next"],
        },
    )
    assert second_response.status_code == 200, second_response.json()
    second = second_response.json()
    assert len(second["items"]) == 1 and second["next"] is None
    assert second["items"][0]["objects"][0]["new_value"] == "无权查看"
    assert "id" not in first["items"][0]
    assert "session_hash" not in first["items"][0]
    assert (
        client.get(
            "/admin/v1/trace",
            params={
                "object_type": "material_batches",
                "object_id": material,
                "cursor": "invalid",
            },
        ).status_code
        == 422
    )
    with auth.connect() as connection:
        connection.execute(
            "INSERT INTO staff_permissions (staff_id,permission_key,effective_at) VALUES (%s,'field.cost',now())",
            (staff_id,),
        )
    allowed = client.get(
        "/admin/v1/trace",
        params={"object_type": "material_batches", "object_id": material},
    ).json()
    assert any(
        row["new_value"] == 456
        for event in allowed["items"]
        for row in event["objects"]
    )

    assert client.get(
        "/admin/v1/trace",
        params={"document_type": "operation", "document_ref": forbidden},
    ).json() == {"items": [], "next": None}
    assert client.get(
        "/admin/v1/trace", params={"object_type": "customers", "object_id": 1}
    ).json() == {"items": [], "next": None}
    assert client.get(
        "/admin/v1/trace", params={"actor_type": "staff", "actor_id": staff_id + 100000}
    ).json() == {"items": [], "next": None}
    with psycopg.connect(database, user="postgres") as db:
        captured = db.execute(
            """SELECT session_hash,network_hash,device_hash FROM trace_events
            WHERE actor_id=%s AND action='auth.login' AND result='applied'""",
            (staff_id,),
        ).fetchone()
        assert all(len(value) == 32 for value in captured)
        legacy = db.execute(
            "SELECT network_hash FROM admin_devices WHERE staff_id=%s", (staff_id,)
        ).fetchone()
        assert legacy and captured[1] != legacy[0]
    assert client.post("/admin/v1/auth/logout").status_code == 200
    with auth.connect() as db:
        assert (
            db.execute(
                "SELECT count(*) AS n FROM admin_trace_events WHERE actor_id=%s AND action='auth.logout'",
                (staff_id,),
            ).fetchone()["n"]
            == 1
        )

    other_id, other_credentials = employee(auth)
    with auth.connect() as connection:
        connection.execute(
            "INSERT INTO staff_permissions (staff_id,permission_key,effective_at) VALUES (%s,'module.inventory:read',now())",
            (other_id,),
        )
    enroll_totp(client, other_credentials, times[0])
    assert (
        client.get(
            "/admin/v1/trace",
            params={
                "object_type": "material_batches",
                "object_id": material,
                "limit": 1,
                **first["next"],
            },
        ).status_code
        == 422
    )
