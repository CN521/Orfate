from psycopg.types.json import Jsonb

from app.outreach.config import TOPICS

TEXT_VERSION = "e7-local-email-v1"
CONSENT = """
    SELECT granted,recorded_at FROM consents WHERE customer_id=%s AND type='marketing' AND channel='email'
    ORDER BY recorded_at DESC,id DESC LIMIT 1
"""


def latest(db, owner):
    return db.execute(CONSENT, (owner,)).fetchone()


def record(db, owner, granted, source, when):
    db.execute(
        """
        INSERT INTO consents(customer_id,channel,type,granted,recorded_at,source,text_version)
        VALUES (%s,'email','marketing',%s,%s,%s,%s)
        """,
        (owner, granted, when, source, TEXT_VERSION),
    )


def email_settings(db, owner):
    row = db.execute(
        "SELECT notifications FROM preferences WHERE customer_id=%s AND deleted_at IS NULL",
        (owner,),
    ).fetchone()
    current = (
        row["notifications"] if row and isinstance(row["notifications"], dict) else {}
    )
    return {topic: (current.get(topic) or {}).get("email") is True for topic in TOPICS}


def set_email_settings(db, owner, values, now):
    row = db.execute(
        "SELECT notifications FROM preferences WHERE customer_id=%s AND deleted_at IS NULL",
        (owner,),
    ).fetchone()
    old = row["notifications"] if row and isinstance(row["notifications"], dict) else {}
    merged = old | {
        topic: (old.get(topic) or {}) | {"email": enabled}
        for topic, enabled in values.items()
    }
    db.execute(
        """
        INSERT INTO preferences(customer_id,notifications) VALUES (%s,%s)
        ON CONFLICT (customer_id) DO UPDATE SET notifications=EXCLUDED.notifications,
            updated_at=%s,version=preferences.version+1,deleted_at=NULL,deleted_by=NULL
        """,
        (owner, Jsonb(merged), now),
    )


def from_account(db, owner, previous, selected, explicit, now):
    if not any("email" in channel for channel in explicit.values()):
        return
    consent = latest(db, owner)
    granted = bool(consent and consent["granted"])
    opted_in = any(
        channels.get("email") is True
        and (consent is None or not previous[topic]["email"])
        for topic, channels in explicit.items()
    )
    if not granted and opted_in:
        record(db, owner, True, "account_preferences", now)
    elif granted and not any(channels["email"] for channels in selected.values()):
        record(db, owner, False, "account_preferences", now)
