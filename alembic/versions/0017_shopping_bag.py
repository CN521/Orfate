"""Add public line IDs and enforce one active bag per account."""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE carts ADD COLUMN anonymous_expires_at timestamptz;
        ALTER TABLE cart_items ADD COLUMN public_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid();
        ALTER TABLE wishlists ADD COLUMN public_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid();
        UPDATE carts SET anonymous_expires_at=now()+interval '30 days'
            WHERE anonymous_token_hash IS NOT NULL;

        WITH accounts AS (
            SELECT id,min(id) OVER (PARTITION BY customer_id) AS active_id
            FROM carts WHERE customer_id IS NOT NULL AND deleted_at IS NULL
        )
        UPDATE cart_items i SET cart_id=a.active_id,updated_at=now(),version=i.version+1
        FROM accounts a WHERE a.id=i.cart_id AND a.id<>a.active_id AND i.deleted_at IS NULL;

        WITH accounts AS (
            SELECT id,min(id) OVER (PARTITION BY customer_id) AS active_id
            FROM carts WHERE customer_id IS NOT NULL AND deleted_at IS NULL
        )
        UPDATE carts c SET deleted_at=now(),updated_at=now(),version=c.version+1
        FROM accounts a WHERE c.id=a.id AND a.id<>a.active_id;

        WITH totals AS (
            SELECT min(id) AS first_id,sum(quantity) AS units
            FROM cart_items WHERE deleted_at IS NULL
            GROUP BY cart_id,variant_id,for_profile_id HAVING count(*)>1
        )
        UPDATE cart_items i SET quantity=t.units,updated_at=now(),version=i.version+1
        FROM totals t WHERE i.id=t.first_id;

        WITH copies AS (
            SELECT id,row_number() OVER (
                PARTITION BY cart_id,variant_id,for_profile_id ORDER BY id
            ) AS copy
            FROM cart_items WHERE deleted_at IS NULL
        )
        UPDATE cart_items i SET deleted_at=now(),updated_at=now(),version=i.version+1
        FROM copies d WHERE i.id=d.id AND d.copy>1;

        WITH copies AS (
            SELECT id,row_number() OVER (
                PARTITION BY customer_id,product_id,for_profile_id ORDER BY id
            ) AS copy
            FROM wishlists WHERE deleted_at IS NULL
        )
        UPDATE wishlists w SET deleted_at=now(),updated_at=now(),version=w.version+1
        FROM copies d WHERE w.id=d.id AND d.copy>1;

        CREATE UNIQUE INDEX storefront_customer_bag ON carts(customer_id)
            WHERE customer_id IS NOT NULL AND deleted_at IS NULL;
        CREATE UNIQUE INDEX storefront_cart_line ON cart_items(cart_id,variant_id,for_profile_id)
            NULLS NOT DISTINCT WHERE deleted_at IS NULL;
        CREATE UNIQUE INDEX storefront_wishlist_entry ON wishlists(customer_id,product_id,for_profile_id)
            NULLS NOT DISTINCT WHERE deleted_at IS NULL;
        CREATE INDEX storefront_cart_expiry ON carts(anonymous_expires_at)
            WHERE anonymous_token_hash IS NOT NULL;

        CREATE FUNCTION purge_expired_anonymous_bags() RETURNS void
            LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
        AS $$
        DECLARE expired record;
        BEGIN
            FOR expired IN
                SELECT id FROM public.carts
                WHERE anonymous_token_hash IS NOT NULL AND anonymous_expires_at<=CURRENT_TIMESTAMP
                ORDER BY anonymous_expires_at,id FOR UPDATE SKIP LOCKED
            LOOP
                DELETE FROM public.cart_items WHERE cart_id=expired.id;
                DELETE FROM public.carts WHERE id=expired.id;
            END LOOP;
        END
        $$;
        REVOKE ALL ON FUNCTION purge_expired_anonymous_bags() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION purge_expired_anonymous_bags() TO role_worker
    """)


def downgrade():
    raise RuntimeError(
        "Shopping bag migration merges duplicate records. Restore a pre-migration snapshot to roll back."
    )
