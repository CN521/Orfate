"""Klaviyo request shapes, local transport, and HTTPS REST client with suppression polling."""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

from app.core.errors import ApiError
from app.outreach import consents
from app.outreach.config import (
    KLAVIYO_REVISION,
    TOPICS,
    klaviyo_base_url,
    klaviyo_enabled,
)

METRIC = "Orfate Element Changes"
MAX_POLL_PAGES = 20
HTTP_TIMEOUT_SECONDS = 15
SUPPRESSION_REASONS = frozenset(
    {
        "UNSUBSCRIBE",
        "MANUAL_SUPPRESSION",
        "USER_SUPPRESSED",
        "SPAM_COMPLAINT",
        "INVALID_EMAIL",
        "HARD_BOUNCE",
    }
)
FORBIDDEN_PAYLOAD_KEYS = frozenset(
    {
        "birth",
        "birth_date",
        "birth_time",
        "birth_place",
        "birth_enc",
        "scores",
        "raw_scores",
        "pillars",
        "bazi",
        "day_master",
        "composition_values",
    }
)


def _assert_no_forbidden_keys(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower() in FORBIDDEN_PAYLOAD_KEYS:
                raise ValueError(f"Forbidden outreach payload key: {key}")
            _assert_no_forbidden_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_forbidden_keys(item)


def profile_payload(contact, email, granted):
    payload = {
        "data": {
            "type": "profile",
            "attributes": {
                "email": email,
                "external_id": contact["orfate_customer_id"],
                "first_name": contact["display_name"],
                "locale": contact["lang"],
                "properties": {"orfate_email_subscribed": granted},
            },
        }
    }
    _assert_no_forbidden_keys(payload)
    return payload


def suppression_job_payload(email):
    return {
        "data": {
            "type": "profile-suppression-bulk-create-job",
            "attributes": {
                "profiles": {
                    "data": [
                        {
                            "type": "profile",
                            "attributes": {"email": email},
                        }
                    ]
                }
            },
        }
    }


def event_payload(provider_id, event_key, properties, now):
    payload = {
        "data": {
            "type": "event",
            "attributes": {
                "unique_id": event_key,
                "time": now.isoformat(),
                "metric": {"data": {"type": "metric", "attributes": {"name": METRIC}}},
                "profile": {"data": {"type": "profile", "id": provider_id}},
                "properties": properties,
            },
        }
    }
    _assert_no_forbidden_keys(payload)
    return payload


class LocalKlaviyo:
    def sync(self, db, crypto, contact, now):
        owner = contact["customer_id"]
        address = crypto.decrypt(
            "outreach", "outreach_contacts", "email_enc", owner, contact["email_enc"]
        )
        consent = consents.latest(db, owner)
        granted = bool(consent and consent["granted"])
        profile = profile_payload(contact, address, granted)
        db.execute(
            "UPDATE outreach_contacts SET profile_enc=%s,synced_at=%s WHERE customer_id=%s AND generation=%s",
            (
                crypto.encrypt(
                    "outreach", "outreach_contacts", "profile_enc", owner, profile
                ),
                now,
                owner,
                contact["generation"],
            ),
        )
        return contact["provider_id"]

    def send(self, db, crypto, owner, provider_id, event_key, properties, now):
        payload = event_payload(provider_id, event_key, properties, now)
        db.execute(
            """
            INSERT INTO outreach_log(customer_id,category,channel,trigger,status,recorded_at,event_key,provider_payload_enc)
            VALUES (%s,'element_changes','email','current_demand_window','sent',%s,%s,%s)
            ON CONFLICT(event_key) DO NOTHING
            """,
            (
                owner,
                now,
                event_key,
                crypto.encrypt(
                    "outreach",
                    "outreach_log",
                    "provider_payload_enc",
                    event_key,
                    payload,
                ),
            ),
        )

    def poll_suppressions(self, db, now, *, since=None):
        return 0


def _parse_iso_utc(raw, fallback):
    if not isinstance(raw, str) or not raw.strip():
        return fallback
    try:
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            return fallback
        return parsed.astimezone(UTC)
    except ValueError:
        return fallback


def extract_suppressions(page_data, now):
    """Extract (provider_id, external_id, event_id, suppressed_at) from a Klaviyo profiles page."""
    entries = []
    for item in page_data.get("data") or []:
        if not isinstance(item, dict) or item.get("type") != "profile":
            continue
        provider_id = item.get("id")
        attrs = item.get("attributes") or {}
        external_id = attrs.get("external_id")
        subs = (attrs.get("subscriptions") or {}).get("email", {}).get(
            "marketing"
        ) or {}
        consent_state = str(subs.get("consent") or "").upper()
        suppressions = subs.get("suppression") or []
        reasons = {
            str(s.get("reason") or "").upper()
            for s in suppressions
            if isinstance(s, dict)
        }
        if consent_state != "UNSUBSCRIBED" and not (reasons & SUPPRESSION_REASONS):
            continue
        timestamps = [
            _parse_iso_utc(s.get("timestamp"), now)
            for s in suppressions
            if isinstance(s, dict) and s.get("timestamp")
        ]
        if subs.get("consent_timestamp"):
            timestamps.append(_parse_iso_utc(subs.get("consent_timestamp"), now))
        occurred = min(max(timestamps) if timestamps else now, now)
        if not isinstance(provider_id, str) or not (0 < len(provider_id) <= 128):
            continue
        event_id = f"klaviyo-poll:{provider_id}:{int(occurred.timestamp())}"
        entries.append((provider_id, external_id, event_id, occurred))
    return entries


def apply_suppressions(db, entries, now, *, source="klaviyo_suppression_poll"):
    """Idempotently revoke email marketing consent for suppressed Klaviyo contacts."""
    if not entries:
        return 0
    provider_ids = sorted({pid for pid, _, _, _ in entries if pid})
    external_ids = sorted(
        {eid for _, eid, _, _ in entries if isinstance(eid, str) and eid}
    )
    locked = db.execute(
        """
        SELECT c.id, c.orfate_customer_id, t.provider_id
        FROM outreach_contacts t
        JOIN customers c ON c.id = t.customer_id
        WHERE c.deleted_at IS NULL
          AND (t.provider_id = ANY(%s) OR c.orfate_customer_id = ANY(%s))
        ORDER BY c.id FOR UPDATE OF c
        """,
        (provider_ids, external_ids),
    ).fetchall()
    by_provider = {row["provider_id"]: row["id"] for row in locked}
    by_external = {row["orfate_customer_id"]: row["id"] for row in locked}

    applied = 0
    for provider_id, external_id, event_id, at in sorted(entries, key=lambda e: e[3]):
        owner = by_provider.get(provider_id)
        if owner is None and isinstance(external_id, str):
            owner = by_external.get(external_id)
        if owner is None:
            continue
        inserted = db.execute(
            "INSERT INTO klaviyo_unsubscribe_receipts(event_id) VALUES (%s) ON CONFLICT DO NOTHING",
            (event_id,),
        ).rowcount
        if not inserted:
            continue
        current = consents.latest(db, owner)
        if current and current["recorded_at"] > at:
            continue
        if not current or current["granted"]:
            consents.record(db, owner, False, source, at)
        consents.set_email_settings(db, owner, dict.fromkeys(TOPICS, False), now)
        db.execute(
            "UPDATE outreach_contacts SET synced_at=NULL WHERE customer_id=%s", (owner,)
        )
        applied += 1
    return applied


class KlaviyoHttpTransport:
    """Real HTTPS Klaviyo v2024-10-15 client for profile sync, events, and suppression polling."""

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        *,
        revision: str = KLAVIYO_REVISION,
        requester=None,
    ):
        if not api_key or not api_key.strip():
            raise ApiError("service_paused")
        self._api_key = api_key.strip()
        self.base_url = (base_url or klaviyo_base_url()).rstrip("/")
        parsed = urllib.parse.urlsplit(self.base_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ApiError("service_paused")
        self.revision = revision
        self._requester = requester or self._default_request

    def _headers(self, *, has_body: bool):
        headers = {
            "Authorization": f"Klaviyo-API-Key {self._api_key}",
            "revision": self.revision,
            "Accept": "application/vnd.api+json",
        }
        if has_body:
            headers["Content-Type"] = "application/vnd.api+json"
        return headers

    def _default_request(self, method: str, url: str, body: bytes | None):
        req = urllib.request.Request(
            url,
            data=body,
            headers=self._headers(has_body=body is not None),
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw.decode("utf-8")) if raw else {})
        except urllib.error.HTTPError as error:
            status = error.code
            raise ApiError(
                "service_paused",
                {"provider": "klaviyo", "status": status},
            ) from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise ApiError("service_paused", {"provider": "klaviyo"}) from None

    def _request_json(self, method: str, url: str, payload: dict | None = None):
        body = (
            json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode(
                "utf-8"
            )
            if payload is not None
            else None
        )
        status, data = self._requester(method, url, body)
        if not (200 <= status < 300):
            raise ApiError(
                "service_paused",
                {"provider": "klaviyo", "status": status},
            )
        return data

    def sync(self, db, crypto, contact, now):
        owner = contact["customer_id"]
        address = crypto.decrypt(
            "outreach", "outreach_contacts", "email_enc", owner, contact["email_enc"]
        )
        consent = consents.latest(db, owner)
        granted = bool(consent and consent["granted"])
        profile = profile_payload(contact, address, granted)
        response = self._request_json(
            "POST", f"{self.base_url}/profile-import/", profile
        )
        remote_id = (response.get("data") or {}).get("id")
        if not granted:
            self._request_json(
                "POST",
                f"{self.base_url}/profile-suppression-bulk-create-jobs/",
                suppression_job_payload(address),
            )
        resolved_id = contact["provider_id"]
        if (
            isinstance(remote_id, str)
            and 0 < len(remote_id) <= 128
            and remote_id != contact["provider_id"]
        ):
            resolved_id = remote_id
            db.execute(
                """
                UPDATE outreach_contacts
                SET provider_id=%s, profile_enc=%s, synced_at=%s
                WHERE customer_id=%s AND generation=%s
                """,
                (
                    remote_id,
                    crypto.encrypt(
                        "outreach", "outreach_contacts", "profile_enc", owner, profile
                    ),
                    now,
                    owner,
                    contact["generation"],
                ),
            )
        else:
            db.execute(
                """
                UPDATE outreach_contacts
                SET profile_enc=%s, synced_at=%s
                WHERE customer_id=%s AND generation=%s
                """,
                (
                    crypto.encrypt(
                        "outreach", "outreach_contacts", "profile_enc", owner, profile
                    ),
                    now,
                    owner,
                    contact["generation"],
                ),
            )
        return resolved_id

    def send(self, db, crypto, owner, provider_id, event_key, properties, now):
        payload = event_payload(provider_id, event_key, properties, now)
        self._request_json("POST", f"{self.base_url}/events/", payload)
        db.execute(
            """
            INSERT INTO outreach_log(customer_id,category,channel,trigger,status,recorded_at,event_key,provider_payload_enc)
            VALUES (%s,'element_changes','email','current_demand_window','sent',%s,%s,%s)
            ON CONFLICT(event_key) DO NOTHING
            """,
            (
                owner,
                now,
                event_key,
                crypto.encrypt(
                    "outreach",
                    "outreach_log",
                    "provider_payload_enc",
                    event_key,
                    payload,
                ),
            ),
        )

    def poll_suppressions(self, db, now, *, since=None):
        cutoff = since or (now - timedelta(days=7))
        cutoff_iso = cutoff.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        query = urllib.parse.urlencode(
            {
                "filter": f"greater-than(updated,{cutoff_iso})",
                "additional-fields[profile]": "subscriptions",
                "page[size]": "100",
            }
        )
        next_url: str | None = f"{self.base_url}/profiles/?{query}"
        base_host = urllib.parse.urlsplit(self.base_url).hostname
        collected = []
        pages = 0
        while next_url and pages < MAX_POLL_PAGES:
            parsed = urllib.parse.urlsplit(next_url)
            if parsed.scheme != "https" or parsed.hostname != base_host:
                raise ApiError("service_paused", {"provider": "klaviyo"})
            data = self._request_json("GET", next_url)
            collected.extend(extract_suppressions(data, now))
            next_url = (data.get("links") or {}).get("next")
            pages += 1
        return apply_suppressions(db, collected, now)


def configured_transport():
    if not klaviyo_enabled():
        return LocalKlaviyo()
    api_key = os.environ.get("ORFATE_KLAVIYO_API_KEY", "").strip()
    if not api_key:
        raise ApiError("service_paused")
    return KlaviyoHttpTransport(api_key=api_key, base_url=klaviyo_base_url())
