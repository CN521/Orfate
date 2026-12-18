"""Regression for the admin full-birth view (P0, 2026-12-18).

The storefront binds birth ciphertext to the internal ``profiles.id``. The admin
route must decrypt with the same record identifier, and keep its permission,
reauthentication, ownership, audit and no-store boundaries.
"""

import base64
import hashlib
import os
import secrets
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import test_admin_workspace
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from sqlalchemy import create_engine
from test_core_mechanisms import KeyRing, TestMaster

from app.admin import app
from app.admin.auth import SESSION_COOKIE
from app.core.crypto import Envelope
from app.core.service import ServiceLayer
from app.storefront.readings_store import store_birth

admin_setup = test_admin_workspace.local_admin

BIRTH = {
    "calendar": "solar",
    "year": 1991,
    "month": 3,
    "day": 14,
    "hour": 7,
    "minute": 25,
}


def _submission():
    return SimpleNamespace(birth=SimpleNamespace(model_dump=lambda: dict(BIRTH)))


def _customer(connection, marker, suffix):
    return connection.execute(
        """
        INSERT INTO customers (orfate_customer_id, shopify_customer_id, display_name, handle, status)
        VALUES (%s, %s, 'Synthetic', %s, 'active') RETURNING id
        """,
        (
            f"cus_{marker}_{suffix}",
            f"gid://shopify/Customer/{int(marker[:12], 16)}{suffix}",
            f"h_{marker[:12]}_{suffix}",
        ),
    ).fetchone()["id"]


def _profile(connection, customer, marker, suffix):
    return connection.execute(
        """
        INSERT INTO profiles (profile_no, owner_customer_id, is_self, remark, source,
                              reminder_birthday, reminder_change, birth_md)
        VALUES (%s, %s, true, 'Self', 'local', false, false, '0314')
        RETURNING id, profile_no
        """,
        (f"pr_{marker}_{suffix}", customer),
    ).fetchone()


def test_admin_full_birth_view_decrypts_storefront_ciphertext(
    admin_setup, database, monkeypatch, caplog
):
    auth, times, client = admin_setup
    caplog.set_level("DEBUG")
    monkeypatch.setenv(
        "ORFATE_LOCAL_READING_KEY", base64.b64encode(os.urandom(32)).decode()
    )
    from app.core.reading_crypto import configured_crypto

    crypto = configured_crypto()
    master = TestMaster()
    engine = create_engine(
        "postgresql+psycopg://", connect_args=conninfo_to_dict(auth.config.database_url)
    )
    service = ServiceLayer.from_database(
        engine,
        Envelope(master, KeyRing(master)),
        {"staff", "staff_permissions", "alerts"},
    )
    monkeypatch.setattr(app.state, "admin_service", service, raising=False)

    staff, _ = test_admin_workspace.employee(auth)
    marker = uuid4().hex
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).digest()

    with psycopg.connect(
        database, user="role_storefront", autocommit=True, row_factory=dict_row
    ) as storefront:
        owner = _customer(storefront, marker, 1)
        other = _customer(storefront, marker, 2)
        profile = _profile(storefront, owner, marker, 1)
        gone = _profile(storefront, owner, marker, 2)
        foreign = _profile(storefront, other, marker, 3)
        for item in (profile, gone, foreign):
            # Normal storefront write path: ciphertext bound to profiles.id.
            store_birth(
                storefront, crypto, item, _submission(), {"tz": "UTC"}, times[0]
            )

    with auth.connect() as connection:
        connection.execute(
            "UPDATE profiles SET deleted_at = now() WHERE id = %s", (gone["id"],)
        )
        connection.execute(
            """
            INSERT INTO admin_sessions (token_hash, staff_id, staff_version, authenticated_at, last_seen_at)
            SELECT %s, id, version, %s, %s FROM staff WHERE id = %s
            """,
            (token_hash, times[0], times[0], staff),
        )
    client.cookies.set(SESSION_COOKIE, token)

    def grant(*keys):
        with auth.connect() as connection:
            for key in keys:
                connection.execute(
                    "INSERT INTO staff_permissions (staff_id, permission_key, effective_at) VALUES (%s, %s, now())",
                    (staff, key),
                )

    def fresh_ticket():
        receipt = secrets.token_urlsafe(32)
        with auth.connect() as connection:
            connection.execute(
                "UPDATE admin_sessions SET reauth_hash = %s, reauth_until = %s WHERE token_hash = %s",
                (
                    hashlib.sha256(receipt.encode()).digest(),
                    times[0] + timedelta(minutes=5),
                    token_hash,
                ),
            )
        return receipt

    def view(customer, profile_id, ticket=None):
        return client.post(
            f"/admin/v1/customers/{customer}/profiles/{profile_id}/birth-full",
            json={
                "reason": "Synthetic birth review",
                "reauthentication": ticket or fresh_ticket(),
            },
        )

    def audits():
        # role_admin may only append to access_log; read it as the owner.
        with psycopg.connect(
            database, user="postgres", row_factory=dict_row
        ) as connection:
            return connection.execute(
                """
                SELECT count(*) AS total FROM access_log
                WHERE staff_id = %s AND action = 'customer.birth.full_view'
                """,
                (staff,),
            ).fetchone()["total"]

    # Missing module, field or action permission is refused before decrypting.
    assert view(owner, profile["id"]).status_code == 403
    grant("module.customers:read")
    assert view(owner, profile["id"]).status_code == 403
    grant("field.birth")
    assert view(owner, profile["id"]).status_code == 403
    grant("action.birth.full")

    # A ticket that was never issued is not accepted.
    stale = view(owner, profile["id"], ticket=secrets.token_urlsafe(32))
    assert stale.status_code == 403
    assert stale.json()["error"]["code"] == "reauthentication_required"
    assert audits() == 0

    # Authorised and freshly reauthenticated: decrypts the storefront ciphertext.
    result = view(owner, profile["id"])
    assert result.status_code == 200, result.json()
    assert result.headers["cache-control"] == "no-store"
    body = result.json()
    assert body["profile_no"] == profile["profile_no"]
    assert body["birth"] == BIRTH
    assert audits() == 1
    with auth.connect() as connection:
        alert = connection.execute(
            """
            SELECT content FROM alerts
            WHERE type = 'sensitive_birth_view' AND content LIKE %s
            """,
            (f"%{profile['profile_no']}%",),
        ).fetchone()
    assert alert is not None
    assert str(BIRTH["year"]) not in alert["content"]

    # A ticket is single use.
    reused = fresh_ticket()
    assert view(owner, profile["id"], ticket=reused).status_code == 200
    assert view(owner, profile["id"], ticket=reused).status_code == 403

    # Wrong owner and soft-deleted profiles return nothing.
    assert view(owner, foreign["id"]).status_code == 404
    assert view(other, profile["id"]).status_code == 404
    assert view(owner, gone["id"]).status_code == 404
    assert audits() == 2
    with auth.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) AS n FROM admin_trace_events WHERE actor_id=%s AND action='customer.birth.full_view'",
                (staff,),
            ).fetchone()["n"]
            == 2
        )
    # Neither the decrypted birth nor the raw ciphertext reaches the logs.
    logged = caplog.text
    assert "1991" not in logged and '"minute"' not in logged
