"""Store admin passwords, authenticators and opaque sessions."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE admin_credentials (
            staff_id bigint PRIMARY KEY REFERENCES staff(id),
            password_hash text NOT NULL,
            totp_enc bytea,
            last_totp_step bigint,
            failures integer NOT NULL DEFAULT 0,
            locked_until timestamptz
        );
        CREATE TABLE admin_passkeys (
            credential_id bytea PRIMARY KEY,
            staff_id bigint NOT NULL REFERENCES staff(id),
            public_key bytea NOT NULL,
            sign_count bigint NOT NULL,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX ix_admin_passkeys_staff ON admin_passkeys (staff_id);
        CREATE TABLE admin_devices (
            staff_id bigint NOT NULL REFERENCES staff(id),
            device_hash bytea NOT NULL,
            network_hash bytea NOT NULL,
            last_seen_at timestamptz NOT NULL,
            PRIMARY KEY (staff_id, device_hash, network_hash)
        );
        CREATE TABLE admin_sessions (
            token_hash bytea PRIMARY KEY,
            staff_id bigint NOT NULL REFERENCES staff(id),
            staff_version bigint NOT NULL,
            authenticated_at timestamptz NOT NULL,
            last_seen_at timestamptz NOT NULL,
            reauth_hash bytea,
            reauth_until timestamptz
        );
        CREATE INDEX ix_admin_sessions_staff ON admin_sessions (staff_id);
        CREATE TABLE admin_challenges (
            token_hash bytea PRIMARY KEY,
            staff_id bigint NOT NULL REFERENCES staff(id),
            staff_version bigint NOT NULL,
            session_hash bytea REFERENCES admin_sessions(token_hash) ON DELETE CASCADE,
            method text NOT NULL,
            webauthn_challenge bytea,
            totp_pending_enc bytea,
            expires_at timestamptz NOT NULL
        );
        CREATE INDEX ix_admin_challenges_staff ON admin_challenges (staff_id);
        GRANT SELECT, INSERT, UPDATE, DELETE ON
            admin_credentials, admin_passkeys, admin_devices, admin_sessions, admin_challenges
            TO role_admin;
        CREATE VIEW admin_operation_history AS
            SELECT id, operation_no, occurred_at, table_name, record_id, field_name,
                CASE WHEN field_name IN ('status','deleted_at','disabled','published')
                    THEN old_value END AS old_value,
                CASE WHEN field_name IN ('status','deleted_at','disabled','published')
                    THEN new_value END AS new_value
            FROM change_history;
        GRANT SELECT ON admin_operation_history TO role_admin;
    """)


def downgrade():
    raise RuntimeError(
        "Authentication schema rollback requires an approved system snapshot"
    )
