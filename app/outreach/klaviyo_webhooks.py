import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from app.core.errors import ApiError
from app.outreach import consents
from app.outreach.config import TOPICS

UNSUBSCRIBE = {
    "event:klaviyo.unsubscribed_from_email_marketing",
    "event:klaviyo.manually_suppressed_from_email_marketing",
    "event:klaviyo.marked_email_as_spam",
}
CLOCK_SKEW = timedelta(minutes=5)


def events(body, headers, secret, account, now):
    timestamp = headers.get("Klaviyo-Timestamp", "")
    signature = headers.get("Klaviyo-Signature", "")
    try:
        sent_at = parsedate_to_datetime(timestamp)
        if (
            sent_at.utcoffset() is None
            or abs(now - sent_at) > CLOCK_SKEW
            or not hmac.compare_digest(
                hmac.new(
                    secret.encode(), body + timestamp.encode(), hashlib.sha256
                ).hexdigest(),
                signature.lower(),
            )
        ):
            raise ValueError
    except (TypeError, ValueError, OverflowError) as error:
        raise ApiError("webhook_signature_invalid") from error

    try:
        data = json.loads(body)
        meta = data["meta"]
        webhook_id = headers.get("Klaviyo-Webhook-Id")
        if (
            not webhook_id
            or meta["klaviyo_webhook_id"] != webhook_id
            or meta["klaviyo_account_id"] != account
        ):
            raise ApiError("webhook_signature_invalid")
        if type(data["data"]) is not list or len(data["data"]) > 500:
            raise ValueError
        entries = []
        for item in data["data"]:
            if item["topic"] not in UNSUBSCRIBE:
                continue
            event = item["payload"]["data"]
            event_id = item["external_id"]
            profile_id = event["relationships"]["profile"]["data"]["id"]
            stamp = event["attributes"]["timestamp"]
            if type(stamp) is not int or not all(
                isinstance(key, str) and 0 < len(key) <= 128
                for key in (event_id, profile_id)
            ):
                raise ValueError
            occurred_at = datetime.fromtimestamp(stamp, UTC)
            if occurred_at > now + CLOCK_SKEW:
                raise ValueError
            entries.append((profile_id, event_id, min(occurred_at, now)))
        return sorted(entries)
    except (ValueError, KeyError, TypeError, OverflowError, OSError) as error:
        raise ApiError("validation_failed") from error


def apply_unsubscribes(db, entries, now):
    profile_ids = sorted({profile_id for profile_id, _, _ in entries})
    if not profile_ids:
        return
    locked = db.execute(
        """
        SELECT c.id
        FROM outreach_contacts t JOIN customers c ON c.id=t.customer_id
        WHERE t.provider_id=ANY(%s) AND c.deleted_at IS NULL
        ORDER BY c.id FOR UPDATE OF c
        """,
        (profile_ids,),
    ).fetchall()
    known = db.execute(
        """
        SELECT customer_id,provider_id FROM outreach_contacts
        WHERE customer_id=ANY(%s) AND provider_id=ANY(%s)
        """,
        ([row["id"] for row in locked], profile_ids),
    ).fetchall()
    owners = {row["provider_id"]: row["customer_id"] for row in known}
    for provider_id, event_id, at in sorted(entries, key=lambda entry: entry[2]):
        owner = owners.get(provider_id)
        if owner is None:
            continue
        new = db.execute(
            "INSERT INTO klaviyo_unsubscribe_receipts(event_id) VALUES (%s) ON CONFLICT DO NOTHING",
            (event_id,),
        ).rowcount
        current = consents.latest(db, owner)
        if not new or current and current["recorded_at"] > at:
            continue
        if not current or current["granted"]:
            consents.record(db, owner, False, "klaviyo_webhook", at)
        consents.set_email_settings(db, owner, dict.fromkeys(TOPICS, False), now)
        db.execute(
            "UPDATE outreach_contacts SET synced_at=NULL WHERE customer_id=%s", (owner,)
        )
