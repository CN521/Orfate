"""Create the server tables from volume 4, sections 3.2–3.4."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    for filename in ("0001_schema.sql", "0001_guards.sql", "0001_grants.sql"):
        op.execute(Path(__file__).with_name(filename).read_text(encoding="utf-8"))


def downgrade():
    raise RuntimeError(
        "Initial schema rollback requires a system snapshot and approval"
    )
