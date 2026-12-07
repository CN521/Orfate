"""Tests for Work Order 06: Klaviyo HTTPS transport, suppression polling, Beat/AWS wiring, and Shopify Inbox support hook."""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from app.core.errors import ApiError
from app.core.reading_crypto import local_crypto
from app.outreach import config as outreach_config
from app.outreach import consents, reminders
from app.outreach.klaviyo import (
    KlaviyoHttpTransport,
    LocalKlaviyo,
    configured_transport,
    event_payload,
    extract_suppressions,
    profile_payload,
)
from tools.preflight.evidence import PUBLIC_PATHS

ROOT = Path(__file__).resolve().parents[1]


def _local_crypto():
    return local_crypto(b"k" * 32)


def test_klaviyo_config_and_https_origin_validation(monkeypatch):
    monkeypatch.setenv("ORFATE_KLAVIYO_BASE_URL", "https://a.klaviyo.com/api/")
    assert outreach_config.klaviyo_base_url() == "https://a.klaviyo.com/api"

    for bad_url in (
        "http://a.klaviyo.com/api",
        "https://user:pass@a.klaviyo.com/api",
        "https://a.klaviyo.com/api?x=1",
        "https://a.klaviyo.com/api#frag",
    ):
        monkeypatch.setenv("ORFATE_KLAVIYO_BASE_URL", bad_url)
        with pytest.raises(ApiError) as exc:
            outreach_config.klaviyo_base_url()
        assert exc.value.code == "service_paused"

    monkeypatch.setenv(
        "ORFATE_LOCAL_ELEMENT_EMAIL_ORIGIN", "https://orfate-dev-bpug5ck1.myshopify.com"
    )
    assert (
        outreach_config.preference_origin()
        == "https://orfate-dev-bpug5ck1.myshopify.com"
    )

    monkeypatch.setenv("ORFATE_LOCAL_ELEMENT_EMAIL_ORIGIN", "http://127.0.0.1:4178")
    assert outreach_config.preference_origin() == "http://127.0.0.1:4178"

    monkeypatch.setenv("ORFATE_LOCAL_ELEMENT_EMAIL_ORIGIN", "http://example.com")
    with pytest.raises(ApiError) as exc_http:
        outreach_config.preference_origin()
    assert exc_http.value.code == "service_paused"


def test_configured_transport_defaults_to_local_and_requires_key_when_enabled(
    monkeypatch,
):
    monkeypatch.delenv("ORFATE_KLAVIYO_ENABLED", raising=False)
    monkeypatch.delenv("ORFATE_KLAVIYO_API_KEY", raising=False)
    assert isinstance(configured_transport(), LocalKlaviyo)

    monkeypatch.setenv("ORFATE_KLAVIYO_ENABLED", "true")
    with pytest.raises(ApiError) as exc:
        configured_transport()
    assert exc.value.code == "service_paused"

    monkeypatch.setenv("ORFATE_KLAVIYO_API_KEY", "test-key")
    monkeypatch.setenv("ORFATE_KLAVIYO_BASE_URL", "https://a.klaviyo.com/api")
    transport = configured_transport()
    assert isinstance(transport, KlaviyoHttpTransport)
    assert transport.base_url == "https://a.klaviyo.com/api"


def test_payload_rejects_birth_or_score_fields():
    contact = {
        "orfate_customer_id": "cus_safe_1",
        "display_name": "Lin",
        "lang": "en",
    }
    p = profile_payload(contact, "lin@example.com", True)
    assert p["data"]["attributes"]["external_id"] == "cus_safe_1"

    now = datetime(2026, 12, 7, 1, 0, tzinfo=UTC)
    ev = event_payload(
        "01JKLAVIYO",
        "evt-safe-1",
        {"changes": [{"subject": "self", "increased_elements": ["wood"]}]},
        now,
    )
    assert ev["data"]["attributes"]["unique_id"] == "evt-safe-1"

    with pytest.raises(ValueError):
        event_payload(
            "01JKLAVIYO",
            "evt-bad-1",
            {"birth_date": "1992-06-12"},
            now,
        )
    with pytest.raises(ValueError):
        event_payload(
            "01JKLAVIYO",
            "evt-bad-2",
            {"nested": {"raw_scores": {"wood": 0.4}}},
            now,
        )


def test_extract_suppressions_filters_active_and_extracts_unsubscribed():
    now = datetime(2026, 12, 7, 2, 0, tzinfo=UTC)
    page = {
        "data": [
            {
                "type": "profile",
                "id": "01ACTIVE",
                "attributes": {
                    "external_id": "cus_active",
                    "subscriptions": {
                        "email": {
                            "marketing": {"consent": "SUBSCRIBED", "suppression": []}
                        }
                    },
                },
            },
            {
                "type": "profile",
                "id": "01UNSUB",
                "attributes": {
                    "external_id": "cus_unsub",
                    "subscriptions": {
                        "email": {
                            "marketing": {
                                "consent": "UNSUBSCRIBED",
                                "consent_timestamp": "2026-12-07T01:30:00Z",
                                "suppression": [
                                    {
                                        "reason": "UNSUBSCRIBE",
                                        "timestamp": "2026-12-07T01:30:00Z",
                                    }
                                ],
                            }
                        }
                    },
                },
            },
            {
                "type": "profile",
                "id": "01SPAM",
                "attributes": {
                    "external_id": "cus_spam",
                    "subscriptions": {
                        "email": {
                            "marketing": {
                                "consent": "NEVER_SUBSCRIBED",
                                "suppression": [
                                    {
                                        "reason": "SPAM_COMPLAINT",
                                        "timestamp": "2026-12-07T01:45:00Z",
                                    }
                                ],
                            }
                        }
                    },
                },
            },
        ]
    }
    extracted = extract_suppressions(page, now)
    assert [(e[0], e[1]) for e in extracted] == [
        ("01UNSUB", "cus_unsub"),
        ("01SPAM", "cus_spam"),
    ]
    assert all(e[2].startswith("klaviyo-poll:") for e in extracted)


def test_klaviyo_http_transport_blocks_cross_host_pagination_and_errors_without_leaking_key():
    calls = []

    def bad_next(method, url, body):
        calls.append((method, url))
        return 200, {
            "data": [],
            "links": {"next": "https://evil.example.net/profiles?page=2"},
        }

    t = KlaviyoHttpTransport(
        "test-key-a",
        "https://a.klaviyo.com/api",
        requester=bad_next,
    )
    with pytest.raises(ApiError) as exc:
        t.poll_suppressions(None, datetime(2026, 12, 7, 2, 0, tzinfo=UTC))
    assert exc.value.code == "service_paused"
    assert "test-key-a" not in str(exc.value)
    assert "test-key-a" not in json.dumps(exc.value.details)
    assert len(calls) == 1

    def failing(method, url, body):
        return 502, {"errors": [{"detail": "upstream"}]}

    t_err = KlaviyoHttpTransport(
        "test-key-a",
        "https://a.klaviyo.com/api",
        requester=failing,
    )
    with pytest.raises(ApiError) as exc2:
        t_err._request_json("GET", "https://a.klaviyo.com/api/profiles/")
    assert exc2.value.code == "service_paused"
    assert exc2.value.details == {"provider": "klaviyo", "status": 502}
    assert "test-key-a" not in json.dumps(exc2.value.details)


def test_beat_schedule_has_klaviyo_suppression_poll_and_public_paths_unchanged(
    monkeypatch,
):
    monkeypatch.setenv("ORFATE_CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
    from app.tasks import app as celery_app

    assert "klaviyo-suppression-poll" in celery_app.conf.beat_schedule
    assert (
        celery_app.conf.beat_schedule["klaviyo-suppression-poll"]["task"]
        == "app.tasks.sync_klaviyo_suppressions"
    )
    # Ruling 04 Plan A: public ALB remains strictly 2 paths, no /webhooks/klaviyo exposed
    assert PUBLIC_PATHS == frozenset(("/proxy/v1/*", "/webhooks/shopify"))


def test_storefront_shopify_inbox_native_hook_and_no_pii():
    schema = json.loads(
        (
            ROOT
            / "frontend"
            / "storefront"
            / "theme"
            / "config"
            / "settings_schema.json"
        ).read_text(encoding="utf-8")
    )
    setting_ids = {item["id"] for group in schema for item in group.get("settings", [])}
    assert "orfate_shopify_inbox_enabled" in setting_ids
    assert "orfate_support_fallback_url" in setting_ids

    support_ts = (ROOT / "frontend" / "storefront" / "src" / "support.ts").read_text(
        encoding="utf-8"
    )
    assert "openShopifyInbox" in support_ts
    assert "ShopifyChat" in support_ts
    for forbidden in ("birth", "reading", "pillars", "scores"):
        assert forbidden not in support_ts.lower()


def test_klaviyo_http_sync_send_and_suppression_poll_db(database):
    crypto = _local_crypto()
    now = datetime(2026, 12, 7, 2, 0, tzinfo=UTC)
    requests = []

    def fake_requester(method, url, body):
        parsed = json.loads(body.decode("utf-8")) if body else None
        requests.append((method, url, parsed))
        if url.endswith("/profile-import/"):
            return 200, {"data": {"type": "profile", "id": "01KLV_CANONICAL_99"}}
        if url.endswith("/events/"):
            return 202, {}
        if url.endswith("/profile-suppression-bulk-create-jobs/"):
            return 202, {}
        if "/profiles/?" in url:
            return 200, {
                "data": [
                    {
                        "type": "profile",
                        "id": "01KLV_CANONICAL_99",
                        "attributes": {
                            "external_id": "cus_wo06_1",
                            "subscriptions": {
                                "email": {
                                    "marketing": {
                                        "consent": "UNSUBSCRIBED",
                                        "consent_timestamp": (
                                            now - timedelta(minutes=5)
                                        ).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                        "suppression": [
                                            {
                                                "reason": "UNSUBSCRIBE",
                                                "timestamp": (
                                                    now - timedelta(minutes=5)
                                                ).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                            }
                                        ],
                                    }
                                }
                            },
                        },
                    }
                ],
                "links": {"next": None},
            }
        raise AssertionError(f"Unexpected URL: {url}")

    transport = KlaviyoHttpTransport(
        "test-key-b",
        "https://a.klaviyo.com/api",
        requester=fake_requester,
    )

    with psycopg.connect(
        database, user="role_worker", row_factory=dict_row, autocommit=True
    ) as db:
        with psycopg.connect(
            database, user="role_admin", row_factory=dict_row, autocommit=True
        ) as admin:
            cid = admin.execute(
                """
                INSERT INTO customers(orfate_customer_id, display_name, handle, lang, status, onboarded_at)
                VALUES ('cus_wo06_1', 'Mei', 'mei_wo06', 'en', 'active', %s)
                RETURNING id
                """,
                (now - timedelta(days=2),),
            ).fetchone()["id"]
            consents.record(admin, cid, True, "checkout", now - timedelta(days=1))
            consents.set_email_settings(
                admin,
                cid,
                {"element_changes": True, "new_pieces": False, "promotions": False},
                now - timedelta(days=1),
            )
            db.execute(
                """
                INSERT INTO outreach_contacts(customer_id, provider_id, email_enc, generation)
                VALUES (%s, 'local_prov_1', %s, gen_random_uuid())
                """,
                (
                    cid,
                    crypto.encrypt(
                        "outreach",
                        "outreach_contacts",
                        "email_enc",
                        cid,
                        "mei@example.com",
                    ),
                ),
            )

        # 1. Sync contact -> updates provider_id to canonical Klaviyo ID
        contact = db.execute(
            reminders.CONTACT + " AND c.id=%s",
            (cid,),
        ).fetchone()
        resolved_id = transport.sync(db, crypto, contact, now)
        assert resolved_id == "01KLV_CANONICAL_99"
        row = db.execute(
            "SELECT provider_id, synced_at FROM outreach_contacts WHERE customer_id=%s",
            (cid,),
        ).fetchone()
        assert row["provider_id"] == "01KLV_CANONICAL_99"
        assert row["synced_at"] is not None

        # 2. Send event -> POST /events/ and encrypted outreach_log receipt
        transport.send(
            db,
            crypto,
            cid,
            row["provider_id"],
            "wo06-evt-1",
            {"changes": [{"subject": "self", "increased_elements": ["water"]}]},
            now,
        )
        log_count = db.execute(
            "SELECT count(*) AS n FROM outreach_log WHERE event_key='wo06-evt-1' AND status='sent'"
        ).fetchone()["n"]
        assert log_count == 1

        # 3. Poll suppressions -> revokes consent idempotently & clears synced_at
        applied = reminders.sync_suppressions(db, now, transport=transport)
        assert applied == 1
        latest_consent = consents.latest(db, cid)
        assert latest_consent["granted"] is False
        latest_source = db.execute(
            "SELECT source FROM consents WHERE customer_id=%s ORDER BY id DESC LIMIT 1",
            (cid,),
        ).fetchone()["source"]
        assert latest_source == "klaviyo_suppression_poll"
        assert consents.email_settings(db, cid)["element_changes"] is False

        # Second poll is idempotent (receipt already recorded)
        assert reminders.sync_suppressions(db, now, transport=transport) == 0

        # 4. Subsequent sync pushes suppression bulk job for unsubscribed contact
        contact_after = db.execute(
            reminders.CONTACT + " AND c.id=%s",
            (cid,),
        ).fetchone()
        assert transport.sync(db, crypto, contact_after, now) == "01KLV_CANONICAL_99"
        assert any(
            url.endswith("/profile-suppression-bulk-create-jobs/")
            for _, url, _ in requests
        )
        # Ensure env untouched
        assert os.environ.get("ORFATE_KLAVIYO_API_KEY") is None
