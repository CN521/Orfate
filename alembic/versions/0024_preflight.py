"""Expose narrowly scoped projections to the reporting role for F1."""

from pathlib import Path

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        Path(__file__)
        .with_name("0024_preflight_views.sql")
        .read_text(encoding="utf-8-sig")
    )


def downgrade():
    op.execute("""
        DROP VIEW public.preflight_order_retention,public.preflight_approvals,
            public.preflight_settings,public.preflight_piece_series,
            public.preflight_pieces,public.preflight_catalog,public.preflight_backups
    """)
