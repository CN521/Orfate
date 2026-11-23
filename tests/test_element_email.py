import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import psycopg
import pytest
import test_reading_workflow as existing
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.core.reading_crypto import configured_crypto
from app.outreach import consents, reminders
from app.storefront import app
from tools.local_element_email import add_contact, latest_message

readings = existing.readings
LINK = "/preferences/email-link"
ACCOUNT = "local-klaviyo"
WEBHOOK_KEY = "local-klaviyo-test-secret"


@pytest.fixture
def e7(readings, database, monkeypatch):
    from app import tasks

    clock = [datetime(2026, 1, 30, 12, tzinfo=UTC)]
    # Set only the feature's clock. Shopify proxy signatures still use the real clock.
    from importlib import import_module

    for name in (
        "app.storefront.readings",
        "app.storefront.home",
        "app.storefront.email_preferences",
    ):
        monkeypatch.setattr(import_module(name), "now_utc", lambda: clock[0])

    class Clock:
        @staticmethod
        def now(_tz):
            return clock[0]

    monkeypatch.setattr(tasks, "datetime", Clock)
    monkeypatch.setenv("ORFATE_LOCAL_ELEMENT_EMAIL_ENABLED", "true")
    monkeypatch.setenv("ORFATE_KLAVIYO_WEBHOOK_SECRET", WEBHOOK_KEY)
    monkeypatch.setenv("ORFATE_KLAVIYO_WEBHOOK_ACCOUNT", ACCOUNT)

    def db(user="postgres"):
        return psycopg.connect(database, user=user, row_factory=dict_row)

    return readings, clock, db, tasks


def profile(call, customer, name=None):
    changes = {"subject": "other", "name": name, "authorized": True} if name else {}
    reply = call(
        "/readings", values={"birth": existing.BIRTH} | changes, customer=customer
    )
    assert reply.status_code == 200, reply.text
    return reply.json()


def hook(client, provider, event_id, stamp, now, *, valid=True):
    body = json.dumps(
        {
            "data": [
                {
                    "external_id": event_id,
                    "topic": "event:klaviyo.unsubscribed_from_email_marketing",
                    "payload": {
                        "data": {
                            "attributes": {"timestamp": int(stamp.timestamp())},
                            "relationships": {"profile": {"data": {"id": provider}}},
                        }
                    },
                }
            ],
            "meta": {
                "klaviyo_webhook_id": "fixture-webhook",
                "klaviyo_account_id": ACCOUNT,
            },
        }
    ).encode()
    timestamp = format_datetime(now, usegmt=True)
    signature = hmac.new(
        WEBHOOK_KEY.encode(), body + timestamp.encode(), hashlib.sha256
    ).hexdigest()
    return client.post(
        "/webhooks/klaviyo",
        content=body,
        headers={
            "Klaviyo-Timestamp": timestamp,
            "Klaviyo-Webhook-Id": "fixture-webhook",
            "Klaviyo-Signature": signature if valid else "0" * 64,
        },
    )


def test_element_email_boundaries_frequency_merge_and_unsubscribe(e7):
    call, clock, db, tasks = e7
    crypto = configured_crypto()
    customer = existing.onboard(call)
    original = profile(call, customer)
    ends = datetime.fromisoformat(original["reading"]["current_demand"]["valid_until"])
    friend = profile(call, customer, "Private friend")
    profile(call, customer, "No reminder")
    assert (
        call(
            f"/profiles/{friend['profile_id']}",
            method="PATCH",
            customer=customer,
            values={"reminder_change": True},
        ).status_code
        == 200
    )

    with db() as conn:
        provider = add_contact(conn, crypto, customer, "e7-buyer@example.test")
        owner = conn.execute(
            "SELECT id FROM customers WHERE shopify_customer_id=%s", (customer,)
        ).fetchone()["id"]
    settings = {
        "notifications": {
            "element_changes": {"email": True, "sms": True},
            "new_pieces": {"email": True},
        }
    }
    assert (
        call(
            "/preferences", method="PATCH", customer=customer, values=settings
        ).status_code
        == 200
    )
    initial = clock[0]
    clock[0] = ends - timedelta(days=7, seconds=1)
    tasks.scan_element_reminders.run()
    with db() as conn:
        assert not conn.execute(
            "SELECT 1 FROM element_reminders WHERE customer_id=%s", (owner,)
        ).fetchone()

    clock[0] = ends - timedelta(days=4)
    tasks.scan_element_reminders.run()
    tasks.scan_element_reminders.run()
    with db() as conn:
        assert (
            conn.execute(
                "SELECT count(*) AS total FROM element_reminders WHERE customer_id=%s",
                (owner,),
            ).fetchone()["total"]
            == 2
        )
        conn.execute(
            """
            INSERT INTO outreach_log(customer_id,category,channel,status,recorded_at)
            VALUES (%s,'new_pieces','email','sent',%s)
            """,
            (owner, clock[0] - timedelta(days=6)),
        )
    tasks.deliver_element_reminders.run()
    with db() as conn:
        assert {
            row["status"]
            for row in conn.execute(
                "SELECT status FROM outreach_log WHERE customer_id=%s AND category='element_changes'",
                (owner,),
            )
        } == {"deferred"}
        assert conn.execute(
            "SELECT min(attempt_after) AS at FROM element_reminders WHERE customer_id=%s",
            (owner,),
        ).fetchone()["at"] == clock[0] + timedelta(days=1)
    clock[0] += timedelta(days=1)

    def deliver():
        with db("role_worker") as conn:
            return reminders.deliver(conn, crypto, owner, clock[0])

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(
            task.result() for task in (pool.submit(deliver), pool.submit(deliver))
        ) == [0, 1]
    with db() as conn:
        payload = latest_message(conn, crypto, customer)
        assert set(payload) == {"changes", "manage_preferences_url"}
        assert payload["changes"] == [
            {
                "subject": subject,
                "effective_date": ends.date().isoformat(),
                "increased_elements": ["water"],
                "decreased_elements": ["metal"],
            }
            for subject in ("self", "saved_profile")
        ]
        states = conn.execute(
            "SELECT status FROM element_reminders WHERE customer_id=%s ORDER BY id",
            (owner,),
        ).fetchall()
        assert states == [{"status": "sent"}, {"status": "merged"}]
        result = conn.execute(
            "SELECT profile_enc,provider_id FROM outreach_contacts WHERE customer_id=%s",
            (owner,),
        ).fetchone()
        attrs = crypto.decrypt(
            "outreach", "outreach_contacts", "profile_enc", owner, result["profile_enc"]
        )["data"]["attributes"]
        assert set(attrs) == {
            "email",
            "external_id",
            "first_name",
            "locale",
            "properties",
        }
        assert attrs["properties"] == {"orfate_email_subscribed": True}
        assert result["provider_id"] == provider
    assert (
        call("/readings/" + original["reading_id"], customer=customer).json()[
            "reading_id"
        ]
        == original["reading_id"]
    )
    token = payload["manage_preferences_url"].split("#token=", 1)[1]
    assert (
        call(LINK, values={"token": token}).json()["emails"]["element_changes"] is True
    )
    forged = ("b" if token[0] == "a" else "a") + token[1:]
    assert call(LINK, values={"token": forged}).status_code == 403

    with TestClient(app, raise_server_exceptions=False) as client:
        assert (
            hook(
                client, provider, "invalid-hmac", clock[0], clock[0], valid=False
            ).status_code
            == 401
        )
        assert (
            hook(
                client,
                provider,
                "unsubscribe-fixture",
                clock[0] - timedelta(seconds=1),
                clock[0],
            ).status_code
            == 200
        )
        assert (
            hook(
                client,
                provider,
                "unsubscribe-fixture",
                clock[0] - timedelta(seconds=1),
                clock[0],
            ).status_code
            == 200
        )
    assert call(LINK, values={"token": token}).json() == {
        "subscribed": False,
        "emails": dict.fromkeys(("element_changes", "new_pieces", "promotions"), False),
    }
    assert (
        call(
            LINK,
            method="PATCH",
            values={"token": token, "emails": {"element_changes": True}},
        ).status_code
        == 403
    )
    prefs = call("/preferences", customer=customer).json()
    assert prefs["notifications"]["element_changes"] == {"email": False, "sms": True}
    with db() as conn:
        assert consents.latest(conn, owner)["granted"] is False
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM klaviyo_unsubscribe_receipts WHERE event_id=%s",
                ("unsubscribe-fixture",),
            ).fetchone()["n"]
            == 1
        )

    clock[0] += timedelta(seconds=2)
    assert (
        call(
            "/preferences", method="PATCH", customer=customer, values=settings
        ).status_code
        == 200
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        assert (
            hook(client, provider, "old-unsubscribe", initial, clock[0]).status_code
            == 200
        )
    assert call(LINK, values={"token": token}).json()["subscribed"] is True
    response = call(
        LINK,
        method="PATCH",
        values={
            "token": token,
            "emails": {"element_changes": False, "new_pieces": False},
        },
    )
    assert response.status_code == 200 and response.json()["subscribed"] is False
    before_expiry = clock[0]
    clock[0] += timedelta(days=31)
    assert call(LINK, values={"token": token}).status_code == 403
    clock[0] = before_expiry
    assert call(LINK, values={"token": token}).status_code == 200
    with db() as conn:
        assert (
            add_contact(conn, crypto, customer, "e7-rotated@example.test") != provider
        )
    assert call(LINK, values={"token": token}).status_code == 403


def test_current_rollover_lazily_and_by_worker(e7):
    call, clock, db, tasks = e7
    clock[0] = clock[0].replace(year=2025)
    lazy, scheduled = (existing.onboard(call) for _ in range(2))
    one, two = profile(call, lazy), profile(call, scheduled)
    ends = datetime.fromisoformat(one["reading"]["current_demand"]["valid_until"])
    clock[0] = ends + timedelta(minutes=4)
    tasks.refresh_current_demand.run()
    with db() as conn:
        assert conn.execute(
            "SELECT is_current FROM readings WHERE public_id=%s", (two["reading_id"],)
        ).fetchone()["is_current"]
    changed = call("/readings/" + one["reading_id"], customer=lazy)
    assert changed.status_code == 200, changed.text
    assert changed.json()["reading_id"] != one["reading_id"]
    assert (
        changed.json()["reading"]["current_demand"] != one["reading"]["current_demand"]
    )
    clock[0] = ends + timedelta(minutes=5)
    tasks.refresh_current_demand.run()
    tasks.refresh_current_demand.run()
    second = call("/readings/" + two["reading_id"], customer=scheduled).json()
    assert second["reading_id"] != two["reading_id"]
    assert (
        second["reading"]["current_demand"]
        == changed.json()["reading"]["current_demand"]
    )
    with db() as conn:
        for old, new in ((one, changed.json()), (two, second)):
            records = conn.execute(
                "SELECT public_id::text,when_utc,is_current FROM readings WHERE profile_id=(SELECT profile_id FROM readings WHERE public_id=%s) ORDER BY id",
                (old["reading_id"],),
            ).fetchall()
            assert [(row["public_id"], row["is_current"]) for row in records] == [
                (old["reading_id"], False),
                (new["reading_id"], True),
            ]
            assert records[1]["when_utc"] == ends + timedelta(minutes=5)
