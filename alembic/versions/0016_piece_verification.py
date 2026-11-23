"""Scope verification to the active card and its shipment photographs."""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE piece_cards ADD COLUMN shipment_id bigint REFERENCES shipments(id);

        REVOKE SELECT ON piece_cards FROM role_storefront;
        GRANT SELECT (id,piece_id,code_hash,status,deleted_at,shipment_id)
            ON piece_cards TO role_storefront;

        CREATE UNIQUE INDEX storefront_open_verification_alert
            ON alerts(type)
            WHERE type='storefront_verification_failures' AND status='open' AND deleted_at IS NULL;
        CREATE FUNCTION storefront_verification_alert() RETURNS void
            LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
            INSERT INTO public.alerts(type,severity,content,status)
            VALUES ('storefront_verification_failures','important',
                    'An unusually high share of piece verification requests failed.','open')
            ON CONFLICT (type)
                WHERE type='storefront_verification_failures' AND status='open' AND deleted_at IS NULL
            DO NOTHING
        $$;
        REVOKE ALL ON FUNCTION storefront_verification_alert() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION storefront_verification_alert() TO role_storefront
    """)


def downgrade():
    op.execute("""
        DROP FUNCTION storefront_verification_alert();
        DROP INDEX storefront_open_verification_alert;
        REVOKE SELECT (id,piece_id,code_hash,status,deleted_at,shipment_id)
            ON piece_cards FROM role_storefront;
        GRANT SELECT ON piece_cards TO role_storefront;
        ALTER TABLE piece_cards DROP COLUMN shipment_id
    """)
