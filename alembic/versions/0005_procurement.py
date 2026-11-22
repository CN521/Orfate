"""Record individually retriable receipts and batch color baselines."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE purchase_orders ADD COLUMN attachments jsonb NOT NULL DEFAULT '[]';
        ALTER TABLE purchase_order_lines ADD COLUMN received_quantity numeric NOT NULL DEFAULT 0
            CHECK (received_quantity >= 0 AND received_quantity <= quantity);
        ALTER TABLE material_batches ADD COLUMN spot_check_baseline jsonb;
        ALTER TABLE material_batches ADD COLUMN spot_checked_at timestamptz;
        UPDATE material_batches b SET spot_check_baseline=s.samples_xyz
        FROM swatches s WHERE s.id=b.swatch_id;
        CREATE TABLE purchase_receipts (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
            receipt_key varchar(36) NOT NULL UNIQUE,
            purchase_order_line_id bigint NOT NULL REFERENCES purchase_order_lines(id),
            quantity numeric NOT NULL CHECK (quantity > 0),
            location text NOT NULL CHECK (location IN ('production', 'sample')),
            inspection text NOT NULL,
            color_status text NOT NULL,
            material_batch_id bigint REFERENCES material_batches(id),
            product_batch_id bigint REFERENCES product_batches(id),
            recorded_by bigint NOT NULL REFERENCES staff(id),
            swatch_id bigint REFERENCES swatches(id),
            CHECK (num_nonnulls(material_batch_id, product_batch_id) = 1)
        );
        CREATE INDEX ix_purchase_receipts_line ON purchase_receipts(purchase_order_line_id);
        GRANT SELECT, INSERT ON purchase_receipts TO role_admin;
        GRANT USAGE ON SEQUENCE purchase_receipts_id_seq TO role_admin;
        REVOKE INSERT ON swatches FROM role_admin;
    """)


def downgrade():
    raise RuntimeError("Procurement rollback requires an approved database snapshot")
