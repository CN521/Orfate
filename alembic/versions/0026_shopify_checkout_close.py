"""Record a request to close an unpaid Shopify checkout."""

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE orders ADD COLUMN draft_close_reason text
            CHECK (draft_close_reason IN ('customer_requested','payment_expired'));
        ALTER TABLE shopify_checkout_drafts DROP CONSTRAINT shopify_checkout_drafts_state_check;
        ALTER TABLE shopify_checkout_drafts
            ADD CHECK (state IN ('queued','sending','ready','review','delete_confirmed','close_check','closed','close_review')),
            ADD COLUMN close_attempts smallint NOT NULL DEFAULT 0 CHECK (close_attempts>=0);
        CREATE INDEX shopify_checkout_close_requests ON orders(id)
            WHERE draft_close_reason IS NOT NULL AND status='pending_payment';
        GRANT SELECT (state) ON shopify_checkout_drafts TO role_storefront;
        GRANT SELECT (order_id) ON shopify_checkout_drafts TO role_admin;
    """)


def downgrade():
    raise RuntimeError(
        "Checkout closure records require a database snapshot to roll back"
    )
