from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from app.algorithms.engine_adapter import ELEMENTS, reading
from app.core.emergency import STOP_KEY
from app.outreach import consents, current
from app.outreach.config import TOPICS, cap
from app.outreach.klaviyo import configured_transport
from app.outreach.preferences_link import manage_link
from app.storefront import readings_store as store

WEEK = timedelta(days=7)
MONTH = timedelta(days=30)
ADVANCE = timedelta(days=7)
MAX_BATCH = 100

CONTACT = """
    SELECT t.customer_id,t.generation,t.email_enc,t.provider_id,c.display_name,c.lang,c.orfate_customer_id
    FROM outreach_contacts t JOIN customers c ON c.id=t.customer_id
    WHERE c.status='active' AND c.deleted_at IS NULL AND c.onboarded_at IS NOT NULL
"""


def paused(db, *, lock=False):
    if lock:
        db.execute(
            "SELECT pg_advisory_xact_lock_shared(hashtextextended(%s,0))", (STOP_KEY,)
        )
    return (
        db.execute(
            """
        SELECT 1 FROM settings WHERE setting_key=%s AND deleted_at IS NULL
          AND value IS DISTINCT FROM 'false'::jsonb
        """,
            (STOP_KEY,),
        ).fetchone()
        is not None
    )


def scan(db, now, *, owner=None):
    if paused(db):
        return 0
    return db.execute(
        """
        INSERT INTO element_reminders(profile_id,reading_id,customer_id,valid_until,attempt_after)
        SELECT p.id,r.id,c.id,r.valid_until,%s
        """
        + current.CLAUSE
        + """
        AND r.valid_until>%s AND r.valid_until<=%s AND r.current_demand IS NOT NULL
        AND (%s::bigint IS NULL OR c.id=%s)
        AND c.onboarded_at IS NOT NULL AND (p.is_self OR p.reminder_change)
        AND EXISTS (SELECT 1 FROM outreach_contacts t WHERE t.customer_id=c.id)
        AND NOT EXISTS (SELECT 1 FROM element_reminders q WHERE q.reading_id=r.id AND q.profile_id=p.id)
        ORDER BY r.valid_until,r.id LIMIT %s
        ON CONFLICT(profile_id,reading_id) DO NOTHING
        """,
        (now, now, now + ADVANCE, owner, owner, MAX_BATCH),
    ).rowcount


def sync_contacts(db, crypto, now, transport=None):
    if paused(db, lock=True):
        return 0
    transport = transport or configured_transport()
    contacts = db.execute(
        CONTACT
        + """
        AND (t.synced_at IS NULL OR t.synced_at<c.updated_at OR EXISTS (
            SELECT 1 FROM consents e WHERE e.customer_id=c.id AND e.type='marketing' AND e.channel='email'
                AND e.recorded_at>t.synced_at
        ))
        ORDER BY t.customer_id LIMIT %s FOR UPDATE OF c SKIP LOCKED
        """,
        (MAX_BATCH,),
    ).fetchall()
    for contact in contacts:
        transport.sync(db, crypto, contact, now)
    return len(contacts)


def sync_suppressions(db, now, transport=None, *, since=None):
    if paused(db, lock=True):
        return 0
    transport = transport or configured_transport()
    return transport.poll_suppressions(db, now, since=since)


def recipients(db, now):
    rows = db.execute(
        """
        SELECT customer_id FROM element_reminders WHERE status='pending' AND attempt_after<=%s
        GROUP BY customer_id ORDER BY min(attempt_after),customer_id LIMIT %s
        """,
        (now, MAX_BATCH),
    ).fetchall()
    return [row["customer_id"] for row in rows]


def candidates(db, owner, now):
    return db.execute(
        """
        SELECT q.id,q.profile_id,q.valid_until,q.reading_id,p.is_self,p.reminder_change,b.birth_enc,
            r.current_demand,r.is_current
        FROM element_reminders q
        LEFT JOIN profiles p ON p.id=q.profile_id AND p.deleted_at IS NULL AND p.source='local'
            AND p.linked_share_id IS NULL
        LEFT JOIN births b ON b.profile_id=p.id
        LEFT JOIN readings r ON r.id=q.reading_id AND r.profile_id=p.id
        WHERE q.customer_id=%s AND q.status='pending' AND q.attempt_after<=%s
        ORDER BY p.is_self DESC NULLS LAST,q.valid_until,q.id
        """,
        (owner, now),
    ).fetchall()


def mark(db, ids, status):
    if ids:
        db.execute(
            "UPDATE element_reminders SET status=%s WHERE id=ANY(%s)", (status, ids)
        )


def log_wait(db, owner, item, status, now):
    db.execute(
        """
        INSERT INTO outreach_log(customer_id,category,channel,trigger,status,recorded_at,event_key)
        VALUES (%s,'element_changes','email','current_demand_window',%s,%s,%s)
        ON CONFLICT(event_key) DO NOTHING
        """,
        (owner, status, now, f"reminder:{item['id']}:{status}"),
    )


def resume_at(db, owner, now):
    limits = ((WEEK, cap("WEEKLY_CAP", 1, 14)), (MONTH, cap("MONTHLY_CAP", 4, 60)))
    sent = [
        row["recorded_at"]
        for row in db.execute(
            """
            SELECT recorded_at FROM outreach_log WHERE customer_id=%s AND channel='email'
                AND category=ANY(%s) AND status='sent' AND recorded_at>%s AND recorded_at<=%s
            ORDER BY recorded_at DESC LIMIT %s
            """,
            (
                owner,
                list(TOPICS) + ["friend_birthday"],
                now - MONTH,
                now,
                max(n for _, n in limits),
            ),
        ).fetchall()
    ]
    return max([now] + [sent[n - 1] + window for window, n in limits if len(sent) >= n])


def forecast(crypto, item, calculate):
    profile = {"id": item["profile_id"], "birth_enc": item["birth_enc"]}
    inputs = store.decrypt_birth(crypto, profile)["resolved"]
    later = calculate(inputs, item["valid_until"] + timedelta(days=1))["current_demand"]
    if not later:
        return None
    earlier, next_period = item["current_demand"], later["composition"]
    amounts = {element: next_period[element] - earlier[element] for element in ELEMENTS}
    if not any(abs(value) > 0.01 for value in amounts.values()):
        return None
    return {
        "subject": "self" if item["is_self"] else "saved_profile",
        "effective_date": item["valid_until"].date().isoformat(),
        "increased_elements": [
            element for element in ELEMENTS if amounts[element] > 0.01
        ],
        "decreased_elements": [
            element for element in ELEMENTS if amounts[element] < -0.01
        ],
    }


def deliver(db, crypto, owner, now, *, calculate=reading, transport=None):
    if paused(db, lock=True):
        return 0
    customer = db.execute(
        "SELECT id FROM customers WHERE id=%s FOR UPDATE", (owner,)
    ).fetchone()
    if not customer:
        return 0
    entries = candidates(db, owner, now)
    if not entries:
        return 0
    contact = db.execute(CONTACT + " AND c.id=%s", (owner,)).fetchone()
    consent = consents.latest(db, owner)
    if (
        not contact
        or not consent
        or not consent["granted"]
        or not consents.email_settings(db, owner)["element_changes"]
    ):
        mark(db, [item["id"] for item in entries], "cancelled")
        return 0

    delayed_until = resume_at(db, owner, now)
    ready = []
    for item in entries:
        if (
            not item["is_current"]
            or not item["birth_enc"]
            or not (item["is_self"] or item["reminder_change"])
        ):
            mark(db, [item["id"]], "cancelled")
        elif now >= item["valid_until"]:
            mark(db, [item["id"]], "expired")
        elif delayed_until >= item["valid_until"]:
            mark(db, [item["id"]], "expired")
            log_wait(db, owner, item, "frequency_limited", now)
        elif delayed_until > now:
            db.execute(
                "UPDATE element_reminders SET attempt_after=%s WHERE id=%s",
                (delayed_until, item["id"]),
            )
            log_wait(db, owner, item, "deferred", now)
        else:
            change = forecast(crypto, item, calculate)
            if change:
                ready.append((item["id"], change))
            else:
                mark(db, [item["id"]], "unchanged")

    if not ready:
        return 0
    ids = [item for item, _ in ready]
    key = str(
        uuid5(
            NAMESPACE_URL,
            f"orfate:element-reminders:{owner}:" + ",".join(map(str, ids)),
        )
    )
    properties = {
        "changes": [change for _, change in ready],
        "manage_preferences_url": manage_link(
            crypto, owner, contact["generation"], now
        ),
    }
    transport = transport or configured_transport()
    provider_id = transport.sync(db, crypto, contact, now) or contact["provider_id"]
    transport.send(db, crypto, owner, provider_id, key, properties, now)
    mark(db, ids[:1], "sent")
    mark(db, ids[1:], "merged")
    for item_id in ids[1:]:
        log_wait(db, owner, {"id": item_id}, "merged", now)
    return 1
