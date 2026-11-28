"""Keep a durable dispatch record for Shopify checkout drafts."""

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE shopify_checkout_drafts (
            order_id bigint PRIMARY KEY REFERENCES orders(id),
            shop text NOT NULL,
            request_enc bytea,
            state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','sending','ready','review')),
            not_before timestamptz NOT NULL DEFAULT clock_timestamp(),
            claimed_at timestamptz,
            claim_token uuid,
            recoveries smallint NOT NULL DEFAULT 0 CHECK (recoveries>=0),
            draft_id text,
            last_error text,
            CHECK ((request_enc IS NOT NULL) = (state IN ('queued','sending'))),
            CHECK (state <> 'ready' OR draft_id IS NOT NULL)
        );
        CREATE INDEX shopify_checkout_drafts_pending ON shopify_checkout_drafts(shop,not_before,order_id)
            WHERE state IN ('queued','sending');
        GRANT SELECT (order_id,shop), INSERT (order_id,shop,request_enc)
            ON shopify_checkout_drafts TO role_storefront;
        GRANT SELECT, UPDATE ON shopify_checkout_drafts TO role_worker;
    """)


def downgrade():
    op.execute("""
        LOCK TABLE shopify_checkout_drafts IN ACCESS EXCLUSIVE MODE;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM shopify_checkout_drafts) THEN
                RAISE EXCEPTION 'Recorded Shopify draft dispatches require a database snapshot';
            END IF;
        END $$;
        DROP TABLE shopify_checkout_drafts;
    """)
