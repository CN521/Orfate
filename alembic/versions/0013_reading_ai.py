"""Version reading copy and persist interpretation attempts."""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE ai_copy_versions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            version bigint NOT NULL DEFAULT 1,
            provider text NOT NULL CHECK (provider IN ('fixture','fallback')),
            model text NOT NULL,
            prompt text NOT NULL,
            fallback_copy jsonb NOT NULL,
            active boolean NOT NULL DEFAULT false
        );
        CREATE UNIQUE INDEX ux_ai_copy_active ON ai_copy_versions ((1)) WHERE active;
        INSERT INTO ai_copy_versions (provider,model,prompt,fallback_copy,active) VALUES (
            'fixture','local-reading-v1',
            'Write a short English interpretation using only the supplied engine findings. Use plain language. Keep it reflective and avoid predictions, products, percentages and medical advice.',
            '{
                "default": "Draft copy · Notice which element offers support and how that differs from the element most present in this reading. Begin by observing the colors and materials that draw your attention.",
                "robust": "Draft copy · When the birth time is approximate, start with the element patterns that hold across the possible charts. Treat uncertain details as open.",
                "uncertain": "Draft copy · The birth-time range is too broad to suggest a reliable direction. You can reflect on the composition while leaving the interpretation open.",
                "no_current": "Draft copy · Start with the lifetime elements in this reading. You can reflect on those patterns independently of how the current period changes."
            }'::jsonb,true
        );
        ALTER TABLE reading_texts
            ADD COLUMN copy_version_id bigint REFERENCES ai_copy_versions(id),
            ADD COLUMN inputs_enc bytea,
            ADD COLUMN fallback_body text,
            ADD COLUMN deadline_at timestamptz,
            ADD COLUMN job_token uuid,
            ADD COLUMN generation integer NOT NULL DEFAULT 1,
            ADD COLUMN retry_used boolean NOT NULL DEFAULT false;
        CREATE INDEX ix_reading_texts_pending ON reading_texts (deadline_at)
            WHERE status IN ('queued','writing');
        CREATE TABLE ai_call_logs (
            id uuid PRIMARY KEY,
            purpose text NOT NULL,
            provider text NOT NULL,
            model text NOT NULL,
            copy_version_id bigint NOT NULL REFERENCES ai_copy_versions(id),
            input_fields text[] NOT NULL,
            started_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            deadline_at timestamptz NOT NULL,
            elapsed_ms integer,
            outcome text NOT NULL
        );
        CREATE INDEX ix_ai_call_logs_deadline ON ai_call_logs (deadline_at) WHERE outcome='writing';
        GRANT SELECT ON ai_copy_versions TO role_storefront, role_worker;
        GRANT SELECT, INSERT, UPDATE ON ai_copy_versions TO role_admin;
        GRANT SELECT, INSERT, UPDATE ON ai_call_logs TO role_worker;
        GRANT SELECT ON ai_call_logs TO role_admin
    """)


def downgrade():
    raise RuntimeError("AI copy rollback requires an approved database snapshot")
