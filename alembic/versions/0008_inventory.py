"""Inventory request receipts, Shopify count linkage and transactional piece numbering."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE inventory_actions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            request_key uuid NOT NULL UNIQUE, fingerprint text NOT NULL,
            kind text NOT NULL, recorded_by bigint NOT NULL REFERENCES staff(id),
            reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
            variant_id bigint REFERENCES variants(id),
            shopify_batch_key text REFERENCES shopify_write_batches(batch_key),
            result jsonb NOT NULL DEFAULT '{}'
        );
        CREATE UNIQUE INDEX uq_inventory_action_batch ON inventory_actions(shopify_batch_key)
            WHERE shopify_batch_key IS NOT NULL;
        CREATE TABLE piece_number_counters (
            scope text PRIMARY KEY, next_number bigint NOT NULL CHECK (next_number>0)
        );
        INSERT INTO piece_number_counters(scope,next_number)
        SELECT 'global', COALESCE(max(substring(piece_no FROM '^OF-([0-9]{1,15})$')::bigint),0)+1
        FROM pieces;
        ALTER TABLE stock_movements ADD COLUMN shopify_batch_key text REFERENCES shopify_write_batches(batch_key);
        ALTER TABLE shopify_outbox ADD COLUMN finished_at timestamptz;
        CREATE INDEX ix_inventory_outbox_pending
            ON shopify_outbox((payload->>'target')) WHERE status='pending'
            AND action IN ('inventory_set','inventory_adjust');
        CREATE INDEX ix_stock_movement_variant ON stock_movements(variant_id,id DESC);
        CREATE INDEX ix_stock_movement_material ON stock_movements(material_batch_id,id DESC);
        CREATE INDEX ix_piece_batch ON pieces(product_batch_id,id);
        CREATE VIEW admin_inventory_movements AS
            SELECT id,created_at,variant_id,material_batch_id,location,quantity_delta,reason,
                   reference_type,reference_id,shopify_sync_status,shopify_batch_key FROM stock_movements;
        GRANT SELECT ON admin_inventory_movements TO role_admin;
        GRANT SELECT,INSERT,UPDATE ON inventory_actions TO role_admin;
        GRANT SELECT ON inventory_actions TO role_worker;
        GRANT USAGE ON SEQUENCE inventory_actions_id_seq TO role_admin;
        GRANT SELECT,UPDATE ON piece_number_counters TO role_admin;
    """)


def downgrade():
    raise RuntimeError("Inventory rollback requires an approved database snapshot")
