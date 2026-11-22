"""Durable Shopify reconciliation and serialized write queue."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE webhook_events ADD COLUMN source_event_id text;
        ALTER TABLE webhook_events ADD COLUMN resource_gid text;
        CREATE UNIQUE INDEX uq_webhook_event_topic ON webhook_events (source_event_id,topic)
            WHERE source_event_id IS NOT NULL;
        CREATE TABLE shopify_write_batches (
            batch_key text PRIMARY KEY, fingerprint text NOT NULL,
            status text NOT NULL CHECK (status IN ('ready','held')),
            target_count integer NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
            confirmed_by bigint REFERENCES staff(id), confirmed_at timestamptz
        );
        CREATE TABLE shopify_outbox (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            batch_key text NOT NULL REFERENCES shopify_write_batches(batch_key),
            position integer NOT NULL, action text NOT NULL, payload jsonb NOT NULL,
            status text NOT NULL DEFAULT 'pending', attempts integer NOT NULL DEFAULT 0,
            not_before timestamptz NOT NULL DEFAULT now(), written_at timestamptz,
            written_value jsonb, failure text,
            UNIQUE (batch_key,position)
        );
        CREATE INDEX ix_shopify_outbox_pending ON shopify_outbox(id) WHERE status='pending';
        CREATE TABLE shopify_managed_values (
            resource_gid text NOT NULL, field text NOT NULL, expected jsonb,
            written_at timestamptz,
            PRIMARY KEY (resource_gid,field)
        );
        CREATE TABLE shopify_drift (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            resource_gid text NOT NULL, field text NOT NULL, expected jsonb,
            observed jsonb NOT NULL, opened_at timestamptz NOT NULL DEFAULT now(),
            status text NOT NULL DEFAULT 'open', resolved_at timestamptz,
            resolved_by bigint REFERENCES staff(id), resolution_reason text
        );
        CREATE UNIQUE INDEX uq_shopify_open_drift ON shopify_drift(resource_gid,field) WHERE status='open';
        CREATE TABLE shopify_mirror_inventory (
            shopify_id text PRIMARY KEY, payload jsonb NOT NULL, fetched_at timestamptz NOT NULL
        );
        CREATE TABLE shopify_mirror_discounts (
            shopify_id text PRIMARY KEY, payload jsonb NOT NULL, fetched_at timestamptz NOT NULL
        );
        CREATE TABLE shopify_sync_runs (
            run_key text PRIMARY KEY, started_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz, record_count integer, failure text
        );
        GRANT SELECT, INSERT, UPDATE ON shopify_write_batches, shopify_outbox,
            shopify_managed_values, shopify_drift TO role_admin, role_worker;
        GRANT SELECT, INSERT, UPDATE ON shopify_mirror_inventory,
            shopify_mirror_discounts, shopify_sync_runs TO role_worker;
        GRANT SELECT ON shopify_mirror_inventory, shopify_mirror_discounts, shopify_sync_runs TO role_admin;
        GRANT USAGE ON SEQUENCE shopify_outbox_id_seq, shopify_drift_id_seq TO role_admin, role_worker;
    """)


def downgrade():
    raise RuntimeError(
        "Shopify synchronization rollback requires an approved database snapshot"
    )
