"""Record each approved shipment before sending it to Shopify."""

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE shopify_fulfillment_dispatches (
            shipment_id bigint PRIMARY KEY REFERENCES shipments(id),
            order_id bigint NOT NULL UNIQUE REFERENCES orders(id),
            shop text NOT NULL,
            location_gid text NOT NULL,
            order_gid text NOT NULL,
            staff_id bigint NOT NULL REFERENCES staff(id),
            request jsonb NOT NULL,
            state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','sending','confirmed','review')),
            plan jsonb,
            remote_id text UNIQUE,
            attempts integer NOT NULL DEFAULT 0 CHECK (attempts>=0),
            not_before timestamptz NOT NULL DEFAULT clock_timestamp(),
            started_at timestamptz,
            last_error text,
            CHECK ((plan IS NULL)=(started_at IS NULL)),
            CHECK (state NOT IN ('sending','confirmed') OR plan IS NOT NULL),
            CHECK (state<>'confirmed' OR remote_id IS NOT NULL)
        );
        CREATE INDEX shopify_fulfillment_due ON shopify_fulfillment_dispatches(shop,not_before,shipment_id)
            WHERE state IN ('queued','sending');
        GRANT SELECT (shipment_id,order_id,state,request),
              INSERT (shipment_id,order_id,shop,location_gid,order_gid,staff_id,request)
            ON shopify_fulfillment_dispatches TO role_admin;
        GRANT SELECT (order_id) ON shopify_fulfillment_dispatches TO role_storefront;
        GRANT SELECT, UPDATE ON shopify_fulfillment_dispatches TO role_worker;
        GRANT SELECT, DELETE ON shipment_picks TO role_worker;
        GRANT UPDATE (shipment_id) ON piece_photos TO role_worker;
    """)


def downgrade():
    op.execute("""
        LOCK TABLE shopify_fulfillment_dispatches IN ACCESS EXCLUSIVE MODE;
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM shopify_fulfillment_dispatches) THEN
                RAISE EXCEPTION 'Recorded Shopify fulfillments require a database snapshot';
            END IF;
        END $$;
        DROP TABLE shopify_fulfillment_dispatches;
        REVOKE SELECT, DELETE ON shipment_picks FROM role_worker;
        REVOKE UPDATE (shipment_id) ON piece_photos FROM role_worker;
    """)
