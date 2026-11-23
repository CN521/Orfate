"""Store local marketing consent synchronization, element reminders and provider receipts."""

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE outreach_contacts (
            customer_id bigint PRIMARY KEY REFERENCES customers(id),
            provider_id text NOT NULL UNIQUE,
            email_enc bytea NOT NULL,
            generation uuid NOT NULL,
            profile_enc bytea,
            synced_at timestamptz
        );
        CREATE TABLE element_reminders (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            profile_id bigint NOT NULL REFERENCES profiles(id),
            reading_id bigint NOT NULL REFERENCES readings(id),
            customer_id bigint NOT NULL REFERENCES customers(id),
            valid_until timestamptz NOT NULL,
            attempt_after timestamptz NOT NULL,
            status text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','sent','merged','cancelled','expired','unchanged')),
            UNIQUE (profile_id,reading_id)
        );
        CREATE INDEX ix_element_reminders_ready ON element_reminders(attempt_after,customer_id)
            WHERE status='pending';
        ALTER TABLE outreach_log ADD COLUMN event_key text UNIQUE,
            ADD COLUMN provider_payload_enc bytea;
        CREATE INDEX ix_outreach_cap ON outreach_log(customer_id,channel,recorded_at)
            WHERE status='sent';
        CREATE INDEX ix_readings_due ON readings(valid_until,id)
            WHERE is_current AND valid_until IS NOT NULL AND profile_id IS NOT NULL;
        CREATE INDEX ix_email_consent ON consents(customer_id,recorded_at DESC,id DESC)
            WHERE type='marketing' AND channel='email';
        CREATE TABLE klaviyo_unsubscribe_receipts (
            event_id text PRIMARY KEY,
            received_at timestamptz NOT NULL DEFAULT now()
        );
        GRANT SELECT (customer_id,generation,provider_id) ON outreach_contacts TO role_storefront;
        GRANT UPDATE (synced_at) ON outreach_contacts TO role_storefront;
        GRANT SELECT,UPDATE ON outreach_contacts TO role_worker;
        GRANT SELECT,INSERT,UPDATE ON element_reminders TO role_worker;
        GRANT SELECT,INSERT ON klaviyo_unsubscribe_receipts TO role_storefront;
    """)


def downgrade():
    raise RuntimeError(
        "Marketing consent and delivery history requires a database snapshot"
    )
