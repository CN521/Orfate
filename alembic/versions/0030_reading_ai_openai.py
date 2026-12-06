"""Allow OpenAI-compatible provider entries in ai_copy_versions."""

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE ai_copy_versions
            DROP CONSTRAINT IF EXISTS ai_copy_versions_provider_check;
        ALTER TABLE ai_copy_versions
            ADD CONSTRAINT ai_copy_versions_provider_check
            CHECK (provider IN ('fixture','fallback','openai'))
    """)


def downgrade():
    op.execute("""
        ALTER TABLE ai_copy_versions
            DROP CONSTRAINT IF EXISTS ai_copy_versions_provider_check;
        ALTER TABLE ai_copy_versions
            ADD CONSTRAINT ai_copy_versions_provider_check
            CHECK (provider IN ('fixture','fallback'))
    """)
