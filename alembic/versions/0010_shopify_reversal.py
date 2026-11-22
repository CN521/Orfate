"""Preserve the Shopify value observed before dispatching a reversible write."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE shopify_outbox ADD COLUMN before_value jsonb")
    op.execute(
        "CREATE INDEX ix_operation_external_impacts ON operations USING gin (external_impacts jsonb_path_ops)"
    )


def downgrade():
    raise RuntimeError(
        "Shopify reversal rollback requires an approved database snapshot"
    )
