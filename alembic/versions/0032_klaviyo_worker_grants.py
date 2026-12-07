"""Grant role_worker access to klaviyo_unsubscribe_receipts and outreach_contacts inserts."""

from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        GRANT SELECT, INSERT ON TABLE public.klaviyo_unsubscribe_receipts TO role_worker;
        GRANT INSERT ON TABLE public.outreach_contacts TO role_worker;
    """)


def downgrade():
    op.execute("""
        REVOKE INSERT ON TABLE public.outreach_contacts FROM role_worker;
        REVOKE SELECT, INSERT ON TABLE public.klaviyo_unsubscribe_receipts FROM role_worker;
    """)
