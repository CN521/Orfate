"""Expose explicitly public catalog settings to the storefront role."""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE VIEW storefront_catalog_settings AS
        SELECT value AS attribute_minimum FROM settings
        WHERE setting_key='catalog.display_attribute_minimum' AND deleted_at IS NULL
    """)
    op.execute("""
        CREATE VIEW storefront_catalog_promotions AS
        SELECT public_settings->'product_codes' AS product_codes,
               public_settings->>'title' AS title,
               public_settings->>'condition' AS condition,
               public_settings->>'starts_at' AS starts_at,
               public_settings->>'ends_at' AS ends_at
        FROM promo_rules WHERE status='active' AND deleted_at IS NULL
    """)
    op.execute("""
        GRANT SELECT ON storefront_catalog_settings, storefront_catalog_promotions
        TO role_storefront
    """)
    op.execute("""
        CREATE TABLE storefront_restock_requests (
            customer_id bigint NOT NULL REFERENCES customers(id),
            variant_id bigint NOT NULL REFERENCES variants(id),
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            notified_at timestamptz,
            PRIMARY KEY (customer_id,variant_id)
        )
    """)
    op.execute("""
        GRANT SELECT, INSERT ON storefront_restock_requests TO role_storefront
    """)
    op.execute("""
        CREATE UNIQUE INDEX storefront_catalog_open_alert
        ON alerts(type,content) WHERE status='open' AND deleted_at IS NULL
        AND type IN ('storefront_catalog_composition','storefront_catalog_merch_rules')
    """)
    op.execute("""
        CREATE FUNCTION storefront_catalog_alert(product_code text DEFAULT NULL)
        RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog AS $$
            INSERT INTO public.alerts (type,severity,content,status)
            SELECT CASE WHEN $1 IS NULL THEN 'storefront_catalog_merch_rules'
                        ELSE 'storefront_catalog_composition' END,
                   'important',
                   CASE WHEN $1 IS NULL THEN 'Unrecognized catalog rules. Using stock and recency.'
                        ELSE 'Invalid composition for ' || $1 END,
                   'open'
            WHERE $1 IS NULL OR EXISTS (
                SELECT 1 FROM public.products p WHERE p.product_code=$1
                  AND p.published AND NOT p.attributeless AND p.deleted_at IS NULL
            )
            ON CONFLICT (type,content) WHERE status='open' AND deleted_at IS NULL
            AND type IN ('storefront_catalog_composition','storefront_catalog_merch_rules')
            DO NOTHING
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION storefront_catalog_alert(text) FROM PUBLIC")
    op.execute(
        "GRANT EXECUTE ON FUNCTION storefront_catalog_alert(text) TO role_storefront"
    )


def downgrade():
    op.execute("DROP FUNCTION storefront_catalog_alert(text)")
    op.execute("DROP INDEX storefront_catalog_open_alert")
    op.execute("DROP TABLE storefront_restock_requests")
    op.execute("DROP VIEW storefront_catalog_promotions, storefront_catalog_settings")
