"""Persist the refund plan, its idempotency key and confirmed settlement."""

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE shopify_refund_requests (
            id uuid PRIMARY KEY,
            order_id bigint NOT NULL REFERENCES orders(id),
            operation_key text NOT NULL,
            shop text NOT NULL,
            remote_order_id text NOT NULL,
            amount_minor bigint NOT NULL CHECK (amount_minor>0),
            paid_minor bigint NOT NULL,
            refunded_before_minor bigint NOT NULL CHECK (refunded_before_minor>=0),
            line_id text,
            state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','sending','pending','succeeded','review')),
            plan jsonb,
            started_at timestamptz,
            not_before timestamptz NOT NULL DEFAULT clock_timestamp(),
            attempts integer NOT NULL DEFAULT 0 CHECK (attempts>=0),
            remote_refund_id text,
            last_error text,
            CHECK (amount_minor<=paid_minor-refunded_before_minor),
            CHECK ((plan IS NULL) = (started_at IS NULL)),
            CHECK (state NOT IN ('sending','pending','succeeded') OR plan IS NOT NULL),
            CHECK (state NOT IN ('pending','succeeded') OR remote_refund_id IS NOT NULL),
            UNIQUE (order_id,operation_key),
            UNIQUE (shop,remote_refund_id)
        );
        CREATE UNIQUE INDEX shopify_refund_one_open_per_order ON shopify_refund_requests(order_id)
            WHERE state<>'succeeded';
        CREATE INDEX shopify_refunds_due ON shopify_refund_requests(shop,not_before,id)
            WHERE state IN ('queued','sending','pending');
        GRANT SELECT, INSERT, UPDATE ON shopify_refund_requests TO role_worker;
    """)


def downgrade():
    op.execute("""
        LOCK TABLE shopify_refund_requests IN ACCESS EXCLUSIVE MODE;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM shopify_refund_requests) THEN
                RAISE EXCEPTION 'Recorded Shopify refunds require a database snapshot';
            END IF;
        END $$;
        DROP TABLE shopify_refund_requests;
    """)
