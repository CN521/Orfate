from sqlalchemy import select, text

from app.admin.field_access import FIELD_GROUPS, SENSITIVE_ACTIONS
from app.admin.workspace import MODULES
from app.admin_system.approvals import ApprovalService
from app.catalog.writes import ACTIONS, apply_catalog_approval
from app.core.emergency import EmergencyStop

TEMPLATE_CHANGE = "permission_rule.update"
SENSITIVE_GRANT = "grant.sensitive_action"
BIRTH_GRANT = "grant.field_birth"
FIELD_GRANT = "permission.field.grant"
ACCOUNT_CHANGE = "staff.account_status"
MODULE_KEYS = {
    f"module.{module}:{mode}" for module in MODULES for mode in ("read", "write")
}
DIRECT_KEYS = MODULE_KEYS | {
    "system.accounts:read",
    "system.accounts:write",
    "system.emergency_stop",
    "intake.submit",
}
GRANTABLE = DIRECT_KEYS | set(FIELD_GROUPS) | SENSITIVE_ACTIONS


def account_access(user, granted, write=False):
    return (
        user["level"] == "super_admin"
        or "system.accounts:write" in granted
        or not write
        and "system.accounts:read" in granted
    )


def current_grants(unit, staff_id):
    table = unit.service.tables["staff_permissions"]
    return {
        row["permission_key"]: row
        for row in unit.connection.execute(
            select(table)
            .where(
                table.c.staff_id == staff_id,
                table.c.deleted_at.is_(None),
                table.c.effective_at <= unit.now,
            )
            .order_by(table.c.id)
        ).mappings()
    }


def lock_permission_changes(unit):
    unit.connection.execute(
        text(
            "SELECT pg_advisory_xact_lock(hashtextextended('orfate:permission-change', 0))"
        )
    )


def may_grant(operator, subject, granted, key):
    if operator["id"] == subject["id"] or subject["level"] == "super_admin":
        return False
    if operator["level"] == "super_admin":
        return True
    owns = key in granted or (key.endswith(":read") and key[:-4] + "write" in granted)
    return subject["supervisor_id"] == operator["id"] and owns


def insert_grant(unit, subject, key, grantor, *, reviewer=None, template=None):
    if key in current_grants(unit, subject):
        return
    unit.create(
        unit.service.tables["staff_permissions"],
        {
            "staff_id": subject,
            "permission_key": key,
            "effective_at": unit.now,
            "granted_by": grantor,
            "approved_by": reviewer,
            "template_id": template,
        },
    )


def apply_template(unit, row):
    payload = row["details"]["payload"]
    table = unit.service.tables["permission_templates"]
    keys = sorted(set(payload["permissions"]))
    if set(keys) - GRANTABLE:
        raise ValueError("Template contains an unknown permission")
    values = {"name": payload["name"], "permissions": keys}
    existing = unit.connection.scalar(
        select(table.c.id).where(table.c.name == values["name"])
    )
    if existing is not None and existing != row["target_id"]:
        return False
    if row["target_id"] is None:
        unit.create(table, values)
    else:
        unit.change(table, row["target_id"], row["target_version"], values)


def apply_field_grant(unit, row):
    lock_permission_changes(unit)
    service = unit.service
    staff = service.tables["staff"]
    operator = unit.record(staff, row["applicant_id"], lock=True)
    subject = unit.record(staff, row["target_id"], lock=True)
    key = row["details"]["payload"]["key"]
    expected = (
        BIRTH_GRANT
        if key == "field.birth"
        else SENSITIVE_GRANT
        if key in SENSITIVE_ACTIONS
        else FIELD_GRANT
    )
    if (
        key not in set(FIELD_GROUPS) | SENSITIVE_ACTIONS
        or row["operation_key"] != expected
        or not subject
        or subject["deleted_at"] is not None
        or subject["status"] != "active"
        or not may_grant(operator, subject, current_grants(unit, operator["id"]), key)
    ):
        return False
    insert_grant(unit, subject["id"], key, operator["id"], reviewer=row["reviewer_id"])


def approval_service(service, cache):
    return ApprovalService(
        service,
        EmergencyStop(cache, service),
        {
            TEMPLATE_CHANGE: apply_template,
            FIELD_GRANT: apply_field_grant,
            BIRTH_GRANT: apply_field_grant,
            SENSITIVE_GRANT: apply_field_grant,
            **dict.fromkeys(ACTIONS, apply_catalog_approval),
        },
    )
