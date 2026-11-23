"""Persist checkout quotes, pending orders and their temporary inventory holds."""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE orders ADD COLUMN no_price_slip boolean NOT NULL DEFAULT false;
        ALTER TABLE orders ADD COLUMN checkout_email_enc bytea;
        ALTER TABLE orders ADD COLUMN payment_url_enc bytea;
        ALTER TABLE order_items ADD COLUMN unit_price_minor bigint CHECK (unit_price_minor>=0);

        CREATE TABLE checkout_quotes (
            id uuid PRIMARY KEY,
            scope bytea NOT NULL,
            cart_id bigint NOT NULL REFERENCES carts(id) ON DELETE CASCADE,
            fingerprint bytea NOT NULL,
            details_enc bytea,
            expires_at timestamptz NOT NULL,
            order_id bigint UNIQUE REFERENCES orders(id)
        );
        CREATE INDEX checkout_quote_scope ON checkout_quotes(scope,expires_at);

        CREATE TABLE checkout_reservations (
            order_id bigint NOT NULL REFERENCES orders(id),
            variant_id bigint NOT NULL REFERENCES variants(id),
            quantity integer NOT NULL CHECK (quantity>0),
            expires_at timestamptz NOT NULL,
            PRIMARY KEY (order_id,variant_id)
        );
        CREATE INDEX checkout_inventory_holds ON checkout_reservations(variant_id,expires_at);

        GRANT SELECT, INSERT, UPDATE, DELETE ON checkout_quotes TO role_storefront;
        GRANT SELECT, INSERT ON checkout_reservations TO role_storefront;
        GRANT SELECT ON checkout_reservations TO role_admin;
        GRANT SELECT ON checkout_reservations TO role_worker;

        CREATE FUNCTION checkout_lock_variants(bag_id bigint) RETURNS void
            LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
        AS $$
        BEGIN
            PERFORM v.id FROM public.variants v WHERE v.id IN (
                SELECT i.variant_id FROM public.cart_items i
                WHERE i.cart_id=bag_id AND i.deleted_at IS NULL
            ) ORDER BY v.id FOR UPDATE OF v;
        END
        $$;
        REVOKE ALL ON FUNCTION checkout_lock_variants(bigint) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION checkout_lock_variants(bigint) TO role_storefront;

        CREATE FUNCTION purge_expired_checkout_quotes() RETURNS void
            LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
            DELETE FROM public.checkout_quotes WHERE order_id IS NULL AND expires_at<=now()
        $$;
        REVOKE ALL ON FUNCTION purge_expired_checkout_quotes() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION purge_expired_checkout_quotes() TO role_worker;
    """)


def downgrade():
    raise RuntimeError("Checkout data requires a snapshot to roll back")
