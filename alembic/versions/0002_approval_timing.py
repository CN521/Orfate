"""Persist approval timing and reminder state (volume 5 §3.4)."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("approvals", sa.Column("approved_at", sa.DateTime(timezone=True)))
    op.add_column("approvals", sa.Column("execute_after", sa.DateTime(timezone=True)))
    op.add_column("approvals", sa.Column("held_reason", sa.Text()))
    op.add_column(
        "approvals",
        sa.Column(
            "reminders_sent", JSONB(), nullable=False, server_default=sa.text("'[]'")
        ),
    )
    op.create_index(
        "ix_approvals_status_execute_after", "approvals", ["status", "execute_after"]
    )
    op.execute("GRANT INSERT, UPDATE ON approval_rules TO role_worker")
    op.execute("GRANT SELECT (id, level, status, deleted_at) ON staff TO role_worker")


def downgrade():
    raise RuntimeError(
        "Approval schema rollback requires a system snapshot and approval"
    )
