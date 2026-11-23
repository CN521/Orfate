"""Prepare and inspect a synthetic E7 mailbox in a loopback test database."""

import argparse
import json
import os
import re
from datetime import UTC, datetime
from uuid import uuid4

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from app.core.reading_crypto import configured_crypto
from app.outreach import consents, current, reminders
from app.outreach.config import TOPICS

TEST_EMAIL = re.compile(r"[a-z0-9][a-z0-9._+-]{0,62}@[a-z0-9.-]+\.test")


def add_contact(db, crypto, customer, address):
    if not TEST_EMAIL.fullmatch(address):
        raise ValueError("Use a synthetic email ending in .test.")
    owner = db.execute(
        """
        SELECT id FROM customers WHERE shopify_customer_id=%s AND status='active'
            AND onboarded_at IS NOT NULL AND deleted_at IS NULL FOR UPDATE
        """,
        (customer,),
    ).fetchone()
    if not owner:
        raise ValueError("Open the local account and finish onboarding first.")
    key = owner["id"]
    current = db.execute(
        "SELECT provider_id,email_enc FROM outreach_contacts WHERE customer_id=%s",
        (key,),
    ).fetchone()
    if current and address == crypto.decrypt(
        "outreach", "outreach_contacts", "email_enc", key, current["email_enc"]
    ):
        return current["provider_id"]
    if current:
        now = datetime.now(UTC)
        consents.record(db, key, False, "local_contact_replaced", now)
        consents.set_email_settings(db, key, dict.fromkeys(TOPICS, False), now)
    provider = "LOCAL-" + uuid4().hex
    db.execute(
        """
        INSERT INTO outreach_contacts(customer_id,provider_id,email_enc,generation)
        VALUES (%s,%s,%s,%s) ON CONFLICT(customer_id) DO UPDATE
        SET email_enc=EXCLUDED.email_enc,generation=EXCLUDED.generation,profile_enc=NULL,synced_at=NULL,
            provider_id=EXCLUDED.provider_id
        """,
        (
            key,
            provider,
            crypto.encrypt("outreach", "outreach_contacts", "email_enc", key, address),
            uuid4(),
        ),
    )
    return provider


def latest_message(db, crypto, customer):
    row = db.execute(
        """
        SELECT l.event_key,l.provider_payload_enc FROM outreach_log l
        JOIN customers c ON c.id=l.customer_id
        WHERE c.shopify_customer_id=%s AND l.category='element_changes' AND l.status='sent'
            AND l.provider_payload_enc IS NOT NULL
        ORDER BY l.recorded_at DESC,l.id DESC LIMIT 1
        """,
        (customer,),
    ).fetchone()
    if not row:
        raise ValueError(
            "This local account has no simulated element change email yet."
        )
    return crypto.decrypt(
        "outreach",
        "outreach_log",
        "provider_payload_enc",
        row["event_key"],
        row["provider_payload_enc"],
    )["data"]["attributes"]["properties"]


def simulate_window(db, crypto, customer, now):
    candidate = db.execute(
        "SELECT c.id,r.valid_until"
        + current.CLAUSE
        + """
        AND c.shopify_customer_id=%s AND (p.is_self OR p.reminder_change) AND r.valid_until>%s
        AND EXISTS (SELECT 1 FROM outreach_contacts t WHERE t.customer_id=c.id)
        ORDER BY r.valid_until LIMIT 1
        """,
        (customer, now),
    ).fetchone()
    if not candidate:
        raise ValueError(
            "Set a synthetic contact and save a reading with current demand first."
        )
    target = max(now, candidate["valid_until"] - reminders.ADVANCE)
    count = reminders.scan(db, target, owner=candidate["id"])
    sent = reminders.deliver(db, crypto, candidate["id"], target)
    return {"simulated_at": target.isoformat(), "queued": count, "sent": sent}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--customer", required=True, help="Local preview's Shopify customer ID"
    )
    subcommands = parser.add_subparsers(dest="action", required=True)
    contact = subcommands.add_parser(
        "contact", help="Assign a synthetic email before opting in"
    )
    contact.add_argument("--email", required=True)
    subcommands.add_parser(
        "show", help="Read the latest synthetic email and its private preference link"
    )
    subcommands.add_parser(
        "simulate",
        help="Simulate the next seven-day warning window for this test account",
    )
    args = parser.parse_args()
    target = os.environ.get("ORFATE_ELEMENT_EMAIL_TEST_DATABASE_URL", "").replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    try:
        options = conninfo_to_dict(target)
        if options.get("host") not in {"localhost", "127.0.0.1"} or options.get(
            "hostaddr"
        ) not in {None, "127.0.0.1"}:
            raise ValueError(
                "Set ORFATE_ELEMENT_EMAIL_TEST_DATABASE_URL to a loopback test database."
            )
        crypto = configured_crypto()
        with psycopg.connect(target, row_factory=dict_row, connect_timeout=5) as db:
            if args.action == "contact":
                result = {
                    "local_provider_id": add_contact(
                        db, crypto, args.customer, args.email.strip().lower()
                    )
                }
            elif args.action == "show":
                result = latest_message(db, crypto, args.customer)
            else:
                result = simulate_window(db, crypto, args.customer, datetime.now(UTC))
            print(json.dumps(result, indent=2))
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
