"""Enforce immutable operations; the previously deployed image must use the N+1a writer."""

from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade():
    # The previously deployed image must use the N+1a writer.
    op.execute("""
        CREATE TRIGGER operations_append_only
        BEFORE UPDATE OR DELETE OR TRUNCATE ON public.operations
        FOR EACH STATEMENT EXECUTE FUNCTION public.reject_ledger_change();

        REVOKE UPDATE, DELETE, TRUNCATE ON TABLE public.operations FROM
            PUBLIC, role_admin, role_worker, role_storefront, role_intake, role_readonly;
    """)


def downgrade():
    raise RuntimeError(
        "Operations ledger rollback requires an approved compatible release or system snapshot"
    )
