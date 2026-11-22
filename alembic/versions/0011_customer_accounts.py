"""Record idempotent customer profile updates and index yearly changes."""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE customer_profile_requests (
            customer_id bigint NOT NULL REFERENCES customers(id),
            request_key varchar(128) NOT NULL,
            fingerprint bytea NOT NULL,
            result jsonb NOT NULL,
            expires_at timestamptz NOT NULL,
            PRIMARY KEY (customer_id, request_key)
        )
    """)
    op.execute("""
        CREATE INDEX ix_customer_name_changes_year
        ON customer_name_changes (customer_id, changed_at)
    """)
    op.execute("""
        GRANT SELECT, INSERT, DELETE ON customer_profile_requests TO role_storefront
    """)


def downgrade():
    raise RuntimeError(
        "Customer profile rollback requires an approved database snapshot"
    )
