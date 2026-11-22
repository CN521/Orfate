"""Add permission templates and restricted administration audit views."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE permission_templates (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
            version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
            name text NOT NULL UNIQUE,
            permissions jsonb NOT NULL CHECK (jsonb_typeof(permissions) = 'array')
        );
        INSERT INTO permission_templates (name, permissions) VALUES
            ('设计', '["module.library:read","module.composition:read","module.custom_design:read"]'),
            ('运营', '["module.products:read","module.orders:read","module.promotions:read"]'),
            ('采购', '["module.procurement:read","module.inventory:read"]'),
            ('客服', '["module.orders:read","module.aftersales:read","module.support:read"]'),
            ('财务', '["module.orders:read","module.analytics:read"]');
        ALTER TABLE staff ADD COLUMN template_id bigint REFERENCES permission_templates(id);
        ALTER TABLE staff_permissions ADD COLUMN template_id bigint REFERENCES permission_templates(id);
        ALTER TABLE admin_passkeys ADD COLUMN attested_hardware boolean NOT NULL DEFAULT false;
        ALTER TABLE admin_sessions ADD COLUMN reauth_hardware boolean NOT NULL DEFAULT false;
        CREATE VIEW admin_access_audit AS
            SELECT id, accessed_at, staff_id, customer_id, action, object_ref FROM access_log;
        CREATE VIEW admin_change_audit AS
            SELECT id, occurred_at, actor_type, actor_id, table_name, record_id,
                   field_name, old_value, new_value, reason, operation_no FROM change_history;
        GRANT SELECT ON admin_access_audit, admin_change_audit TO role_admin;
        GRANT SELECT, INSERT, UPDATE ON permission_templates TO role_admin, role_worker;
        GRANT USAGE ON SEQUENCE permission_templates_id_seq TO role_admin, role_worker;
        GRANT SELECT ON staff TO role_worker;
        GRANT UPDATE (version) ON staff TO role_worker;
        GRANT UPDATE ON approval_rules, staff_permissions TO role_worker;
        GRANT INSERT ON approval_rules, staff_permissions TO role_worker;
        GRANT USAGE ON SEQUENCE approval_rules_id_seq, staff_permissions_id_seq TO role_worker;
        INSERT INTO approval_rules
            (operation_key, conditions, approval_method, reviewer_role, requirements, cooldown_minutes, priority, status)
        SELECT v.operation_key, v.conditions::jsonb, 'role', 'super_admin',
               jsonb_build_object('reason_required', true, 'reauth_required', true), 0, 100, 'active'
        FROM (VALUES
            ('data.bulk_delete', '{}'),
            ('price.bulk_update', '{"min_count": 21}'),
            ('price.bulk_update', '{"above_change_pct": 30}'),
            ('task.disable', '{}'),
            ('settings.algorithm', '{}'),
            ('emergency_stop.release', '{}')
        ) AS v(operation_key, conditions)
        WHERE NOT EXISTS (
            SELECT 1 FROM approval_rules r WHERE r.operation_key=v.operation_key AND r.deleted_at IS NULL
        );
    """)


def downgrade():
    raise RuntimeError("Governance rollback requires an approved database snapshot")
