from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from redis import Redis
from sqlalchemy.exc import IntegrityError

from app.admin import workspace
from app.admin.auth import SESSION_COOKIE
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin_system import governance as g
from app.admin_system.approval_policy import LOCKED, Rule, can_cancel, can_expedite
from app.admin_system.approvals import FREEZE, RULE_UPDATE, UNFREEZE, WAITING
from app.core.config import celery_broker_url
from app.core.emergency import lock_emergency
from app.core.errors import ApiError
from app.core.logging import audit_value
from app.core.service import Actor, WriteConflict

router = APIRouter(prefix="/admin/v1/governance")


class AccountInput(ConfirmedAction):
    account: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.@-]{1,79}$")
    level: Literal["employee", "admin"] = "employee"
    department: str = Field(min_length=1, max_length=80)
    supervisor_id: int = Field(gt=0)
    template_id: int | None = None


class PermissionInput(ConfirmedAction):
    key: str = Field(max_length=80)
    revoke: bool = False


class StatusInput(ConfirmedAction):
    status: Literal["active", "disabled"]


class TemplateSync(ConfirmedAction):
    template_id: int = Field(gt=0)
    version: int = Field(gt=0)


class RuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str = Field(pattern=r"^[a-z_]+(\.[a-z_]+)+$", max_length=80)
    mode: Literal["none", "supervisor", "role", "two_person", "two_super_admins"]
    priority: int = Field(default=0, ge=0, le=10000)
    min_count: int | None = Field(default=None, ge=1)
    min_change_pct: float | None = Field(
        default=None, ge=0, le=100, allow_inf_nan=False
    )
    departments: list[str] | None = Field(default=None, max_length=30)
    above_change_pct: float | None = Field(
        default=None, ge=0, le=100, allow_inf_nan=False
    )
    approver_role: Literal["employee", "admin", "super_admin"] | None = None
    cooldown_minutes: int = Field(default=0, ge=0, le=129600)
    reason_required: bool = True
    reauth_required: bool = True


class ApprovalInput(ConfirmedAction):
    action: Literal[
        "staff.freeze",
        "staff.unfreeze",
        "emergency_stop.release",
        "approval_rule.update",
        "permission_rule.update",
    ]
    scheduled_at: datetime | None = None
    target_id: int | None = Field(default=None, gt=0)
    target_version: int | None = Field(default=None, gt=0)
    rule: RuleInput | None = None
    locked_cooldown_minutes: int | None = Field(default=None, ge=10, le=129600)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    permissions: list[str] = Field(default_factory=list, max_length=80)


class DecisionInput(ConfirmedAction):
    scheduled_at: datetime | None = None


def require_super(user):
    if user["level"] != "super_admin":
        raise ApiError("forbidden")


def require_accounts(connection, user, *, write=False):
    if not g.account_access(user, workspace.permissions(connection, user), write):
        raise ApiError("forbidden")


def mutation_operator(unit, session, *, super_only=False):
    lock_emergency(unit.connection)
    row = unit.record(unit.service.tables["staff"], session["id"], lock=True)
    if (
        not row
        or row["deleted_at"] is not None
        or row["status"] != "active"
        or row["version"] != session["version"]
    ):
        raise ApiError("login_required")
    if super_only:
        require_super(row)
    elif not g.account_access(row, g.current_grants(unit, row["id"]), write=True):
        raise ApiError("forbidden")
    return row


@router.get("/accounts")
def accounts(auth: Auth, user: Staff):
    with auth.connect() as connection:
        require_accounts(connection, user)
        return connection.execute("""
            SELECT s.id, s.account, s.level, s.department, s.supervisor_id, s.status,
                   s.template_id, t.name AS template,
                   CASE WHEN s.level='super_admin' OR EXISTS
                     (SELECT 1 FROM admin_passkeys p WHERE p.staff_id=s.id) THEN 'webauthn'
                     WHEN c.totp_enc IS NOT NULL THEN 'totp' ELSE s.second_factor_method END AS factor,
                   d.last_login, COALESCE(d.devices, 0) AS devices
            FROM staff s LEFT JOIN permission_templates t ON t.id=s.template_id
            LEFT JOIN admin_credentials c ON c.staff_id=s.id
            LEFT JOIN LATERAL (
                SELECT max(last_seen_at) AS last_login, count(DISTINCT device_hash) AS devices
                FROM admin_devices WHERE staff_id=s.id
            ) d ON TRUE
            WHERE s.deleted_at IS NULL ORDER BY s.department, s.account
        """).fetchall()


@router.get("/accounts/{staff_id}/permissions")
def account_permissions(staff_id: int, auth: Auth, user: Staff):
    with auth.connect() as connection:
        require_accounts(connection, user)
        subject = connection.execute(
            "SELECT id, level, supervisor_id FROM staff WHERE id=%s AND deleted_at IS NULL",
            (staff_id,),
        ).fetchone()
        if subject is None:
            raise ApiError("not_found")
        granted = workspace.permissions(connection, user)
        rows = connection.execute(
            """
            SELECT p.permission_key, p.effective_at, p.template_id, src.account AS granted_by,
                   reviewer.account AS approved_by
            FROM staff_permissions p LEFT JOIN staff src ON src.id=p.granted_by
            LEFT JOIN staff reviewer ON reviewer.id=p.approved_by
            WHERE p.staff_id=%s AND p.deleted_at IS NULL AND p.effective_at<=%s
            ORDER BY p.permission_key
        """,
            (staff_id, auth.clock()),
        ).fetchall()
        return {
            "grants": rows,
            "manageable": sorted(
                key for key in g.GRANTABLE if g.may_grant(user, subject, granted, key)
            ),
        }


@router.get("/templates")
def templates(auth: Auth, user: Staff):
    with auth.connect() as connection:
        require_accounts(connection, user)
        return connection.execute("""
            SELECT t.id, t.name, t.version, t.permissions, COALESCE(
                (SELECT json_agg(s.account ORDER BY s.account) FROM staff s
                 WHERE s.template_id=t.id AND s.deleted_at IS NULL), '[]'::json
            ) AS accounts FROM permission_templates t ORDER BY t.name
        """).fetchall()


@router.get("/rules")
def rules(auth: Auth, user: Staff):
    require_super(user)
    with auth.connect() as connection:
        records = connection.execute("""
            SELECT id, version, operation_key, approval_method, priority, conditions,
                   reviewer_role, cooldown_minutes, requirements FROM approval_rules
            WHERE status='active' AND deleted_at IS NULL ORDER BY operation_key, priority DESC
        """).fetchall()
        cooldown = connection.execute(
            "SELECT value FROM settings WHERE setting_key='locked_cooldown_minutes' AND deleted_at IS NULL"
        ).fetchone()
    return {
        "rules": records,
        "locked": sorted(LOCKED),
        "cooldown": cooldown["value"] if cooldown else 10,
    }


@router.get("/audit")
def audit(
    auth: Auth,
    user: Staff,
    before: int | None = None,
    kind: Literal["operations", "access", "history"] = "operations",
):
    require_super(user)
    queries = {
        "operations": "SELECT id, operation_no, type, actor_type, actor_id, status, created_at FROM operation_effective",
        "access": "SELECT * FROM admin_access_audit",
        "history": "SELECT * FROM admin_change_audit",
    }
    with auth.connect() as connection:
        rows = connection.execute(
            queries[kind] + " WHERE id<%s ORDER BY id DESC LIMIT 100",
            (before or 2**63 - 1,),
        ).fetchall()
    return [audit_value(row) for row in rows]


@router.post("/accounts", dependencies=WRITE)
def create_account(body: AccountInput, request: Request, auth: Auth, user: Staff):
    if not body.department.strip():
        raise ApiError("validation_failed")
    with auth.connect() as connection:
        require_accounts(connection, user, write=True)
    if body.level == "admin" or body.supervisor_id != user["id"]:
        require_super(user)
    service = action_service(request, auth, user, body)
    try:
        with service.transaction(
            Actor("staff", user["id"]), "staff.create", reason=body.reason
        ) as unit:
            operator = mutation_operator(unit, user)
            staff = service.tables["staff"]
            supervisor = unit.record(staff, body.supervisor_id, lock=True)
            if (
                not supervisor
                or supervisor["status"] != "active"
                or supervisor["deleted_at"] is not None
            ):
                raise ApiError("validation_failed")
            template = None
            if body.template_id is not None:
                template = unit.record(
                    service.tables["permission_templates"], body.template_id, lock=True
                )
                if template is None:
                    raise ApiError("not_found")
            new = unit.create(
                staff,
                {
                    "account": body.account,
                    "level": body.level,
                    "department": body.department.strip(),
                    "status": "active",
                    "supervisor_id": body.supervisor_id,
                    "template_id": body.template_id,
                },
            )
            owned = g.current_grants(unit, user["id"])
            for key in template["permissions"] if template else []:
                if key not in g.DIRECT_KEYS:
                    continue
                if not g.may_grant(operator, new, owned, key):
                    raise ApiError("forbidden")
                g.insert_grant(
                    unit, new["id"], key, user["id"], template=body.template_id
                )
    except IntegrityError as error:
        raise ApiError("operation_conflict") from error
    return {"id": new["id"]}


@router.post("/accounts/{staff_id}/status", dependencies=WRITE)
def account_status(
    staff_id: int, body: StatusInput, request: Request, auth: Auth, user: Staff
):
    with auth.connect() as connection:
        require_accounts(connection, user, write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "staff.account_status", reason=body.reason
    ) as unit:
        mutation_operator(unit, user)
        staff = service.tables["staff"]
        subject = unit.record(staff, staff_id, lock=True)
        if not subject or subject["deleted_at"] is not None:
            raise ApiError("not_found")
        if (
            staff_id == user["id"]
            or subject["level"] == "super_admin"
            or (
                user["level"] != "super_admin"
                and subject["supervisor_id"] != user["id"]
            )
        ):
            raise ApiError("forbidden")
        if subject["status"] != body.status:
            unit.change(staff, staff_id, subject["version"], {"status": body.status})
    return {"status": body.status}


def approval_runtime():
    try:
        url = celery_broker_url()
    except RuntimeError as error:
        raise ApiError("service_paused") from error
    return Redis.from_url(url, socket_timeout=3, socket_connect_timeout=3)


@router.post("/accounts/{staff_id}/permissions", dependencies=WRITE)
def change_permission(
    staff_id: int, body: PermissionInput, request: Request, auth: Auth, user: Staff
):
    with auth.connect() as connection:
        require_accounts(connection, user, write=True)
    if body.key not in g.GRANTABLE:
        raise ApiError("validation_failed")
    service = action_service(request, auth, user, body)
    actor = Actor("staff", user["id"])
    with service.transaction(actor, "permission.change", reason=body.reason) as unit:
        operator = mutation_operator(unit, user)
        staff = service.tables["staff"]
        subject = unit.record(staff, staff_id, lock=True)
        if not subject or subject["deleted_at"] is not None:
            raise ApiError("not_found")
        existing = g.current_grants(unit, staff_id).get(body.key)
        owned = g.current_grants(unit, user["id"])
        can_revoke = (
            body.revoke
            and staff_id != user["id"]
            and (
                user["level"] == "super_admin" or subject["supervisor_id"] == user["id"]
            )
        )
        if operator["status"] != "active" or not (
            can_revoke or g.may_grant(operator, subject, owned, body.key)
        ):
            raise ApiError("forbidden")
        if body.revoke:
            if existing:
                table = service.tables["staff_permissions"]
                unit.recycle(table, existing["id"], existing["version"])
            return {"changed": bool(existing)}
        if existing:
            return {"changed": False}
        if body.key in g.DIRECT_KEYS:
            g.insert_grant(unit, staff_id, body.key, user["id"])
            return {"changed": True}
        action = (
            g.BIRTH_GRANT
            if body.key == "field.birth"
            else g.SENSITIVE_GRANT
            if body.key in g.SENSITIVE_ACTIONS
            else g.FIELD_GRANT
        )
        with approval_runtime() as cache:
            approval = g.approval_service(service, cache)._submit(
                unit,
                actor,
                action,
                {"key": body.key},
                scheduled_at=None,
                target=("staff", staff_id),
                count=1,
                change_pct=0,
                impacts=None,
                reauthenticated=True,
            )
        return {"approval_id": approval["id"]}


@router.post("/accounts/{staff_id}/template", dependencies=WRITE)
def sync_template(
    staff_id: int, body: TemplateSync, request: Request, auth: Auth, user: Staff
):
    require_super(user)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "permission.template_sync", reason=body.reason
    ) as unit:
        mutation_operator(unit, user, super_only=True)
        staff = service.tables["staff"]
        subject = unit.record(staff, staff_id, lock=True)
        template = unit.record(
            service.tables["permission_templates"], body.template_id, lock=True
        )
        if not subject or subject["deleted_at"] is not None or not template:
            raise ApiError("not_found")
        if subject["id"] == user["id"] or subject["level"] == "super_admin":
            raise ApiError("forbidden")
        if (
            template["version"] != body.version
            or set(template["permissions"]) - g.GRANTABLE
        ):
            raise ApiError("operation_conflict")
        grants = g.current_grants(unit, staff_id)
        target = set(template["permissions"]) & g.DIRECT_KEYS
        for key, row in grants.items():
            if row["template_id"] is not None and (
                key not in target or row["template_id"] != body.template_id
            ):
                unit.recycle(
                    service.tables["staff_permissions"], row["id"], row["version"]
                )
        for key in sorted(target):
            g.insert_grant(unit, staff_id, key, user["id"], template=body.template_id)
        if subject["template_id"] != body.template_id:
            unit.change(
                staff, staff_id, subject["version"], {"template_id": body.template_id}
            )
    return {"synced": True}


def approval_actions(row, user, can_review):
    super_admin = user["level"] == "super_admin"
    staff_id = user["id"]
    status = row["status"]
    target = row["target_id"] if row["target_type"] == "staff" else None
    result = ["approve"] if can_review and status == "pending" else []
    if (
        status in (*WAITING, "held")
        or (status == "pending" and row["applicant_id"] == staff_id)
    ) and can_cancel(
        canceller_is_super=super_admin,
        canceller_id=staff_id,
        requester_id=row["applicant_id"],
        target_staff_id=target,
    ):
        result.append("cancel")
    if (
        status in ("pending", *WAITING)
        and staff_id == row["applicant_id"]
        and staff_id != target
        and row["operation_key"] not in {FREEZE, UNFREEZE}
    ):
        result.append("reschedule")
    if status in WAITING and can_expedite(
        expediter_id=staff_id,
        expediter_is_super=super_admin,
        requester_id=row["applicant_id"],
        approver_id=row["reviewer_id"],
    ):
        result.append("expedite")
    if (
        status == "held"
        and super_admin
        and row["held_reason"] in {"emergency_stop", "overdue"}
    ):
        result.append("confirm")
    return result


@router.get("/approvals")
def approvals(
    auth: Auth,
    request: Request,
    scope: Literal["mine", "review", "all"] = "review",
    before: int | None = None,
    passive: bool = False,
):
    user = auth.session(request.cookies.get(SESSION_COOKIE), touch=not passive)
    if not user:
        raise ApiError("login_required")
    if scope == "all":
        require_super(user)
    with auth.connect() as connection:
        mine = {
            x["id"]
            for x in workspace._approvals(
                connection, user, workspace.permissions(connection, user), auth.clock()
            )
        }
        clauses = {
            "mine": "a.applicant_id=%s",
            "review": "a.id=ANY(%s::bigint[])",
            "all": "TRUE",
        }
        args = {"mine": (user["id"],), "review": (list(mine),), "all": ()}
        rows = connection.execute(
            """
            SELECT a.id, a.operation_key, a.applicant_id, a.reviewer_id, a.target_type, a.target_id,
                   a.reason, a.details, a.impacts, a.status, a.created_at, a.scheduled_for,
                   a.execute_after, a.held_reason, a.expedited_by, a.rule_id,
                   s.account AS applicant, r.account AS reviewer
            FROM approvals a JOIN staff s ON s.id=a.applicant_id
            LEFT JOIN staff r ON r.id=a.reviewer_id
            WHERE a.deleted_at IS NULL AND a.id<%s AND
        """
            + clauses[scope]
            + " ORDER BY a.id DESC LIMIT 100",
            (before or 2**63 - 1, *args[scope]),
        ).fetchall()
    for row in rows:
        detail = row.pop("details") or {}
        rule = detail.get("rule") or {}
        row["rule"] = {
            key: rule.get(key) for key in ("mode", "cooldown_minutes", "priority")
        }
        if row["operation_key"] in {
            RULE_UPDATE,
            g.TEMPLATE_CHANGE,
            g.FIELD_GRANT,
            g.BIRTH_GRANT,
            g.SENSITIVE_GRANT,
        }:
            row["proposal"] = audit_value(detail.get("payload"))
        row["reason"] = audit_value(row["reason"])
        row["impacts"] = audit_value(row["impacts"])
        row["actions"] = approval_actions(row, user, row["id"] in mine)
    return rows


@router.post("/approvals", dependencies=WRITE)
def submit(body: ApprovalInput, request: Request, auth: Auth, user: Staff):
    require_super(user)
    target = None
    payload = {}
    action = body.action
    if action in {FREEZE, UNFREEZE}:
        if body.target_id is None:
            raise ApiError("validation_failed")
        target = ("staff", body.target_id)
    elif action == RULE_UPDATE:
        if body.locked_cooldown_minutes is not None:
            payload = {"locked_cooldown_minutes": body.locked_cooldown_minutes}
        elif body.rule and body.rule.action not in LOCKED | {FREEZE, UNFREEZE}:
            conditions = {
                "min_count",
                "min_change_pct",
                "above_change_pct",
                "departments",
            }
            initial = body.rule.model_dump(exclude=conditions)
            initial["when"] = {
                key: getattr(body.rule, key)
                for key in sorted(conditions)
                if getattr(body.rule, key) is not None
            }
            try:
                Rule(**initial)
            except ValueError as error:
                raise ApiError("validation_failed") from error
            payload = {
                "rule": initial | {"id": body.target_id},
                "rule_version": body.target_version,
            }
            target = (
                ("approval_rules", body.target_id)
                if body.target_id is not None
                else None
            )
        else:
            raise ApiError("validation_failed")
    elif action == g.TEMPLATE_CHANGE:
        if (
            not body.name
            or not body.name.strip()
            or set(body.permissions) - g.GRANTABLE
        ):
            raise ApiError("validation_failed")
        target = (
            ("permission_templates", body.target_id)
            if body.target_id is not None
            else None
        )
        payload = {
            "name": body.name.strip(),
            "permissions": sorted(set(body.permissions)),
        }
    service = action_service(request, auth, user, body)
    actor = Actor("staff", user["id"])
    try:
        with approval_runtime() as cache:
            runtime = g.approval_service(service, cache)
            with service.transaction(
                actor, "approval.submit", reason=body.reason
            ) as unit:
                mutation_operator(unit, user, super_only=True)
                if (
                    body.locked_cooldown_minutes is not None
                    and action == RULE_UPDATE
                    and body.locked_cooldown_minutes < runtime._cooldown(unit)
                ):
                    raise ApiError("validation_failed")
                if (
                    target
                    and action not in {FREEZE, UNFREEZE}
                    and runtime._target_version(unit, *target) != body.target_version
                ):
                    raise ApiError("operation_conflict")
                row = runtime._submit(
                    unit,
                    actor,
                    action,
                    payload,
                    scheduled_at=body.scheduled_at,
                    target=target,
                    count=1,
                    change_pct=0,
                    impacts=None,
                    reauthenticated=True,
                )
    except (PermissionError, LookupError, ValueError, WriteConflict) as error:
        raise approval_error(error) from error
    return {"id": row["id"], "status": row["status"]}


def approval_error(error):
    if isinstance(error, PermissionError):
        return ApiError("forbidden")
    if isinstance(error, LookupError):
        return ApiError("not_found")
    return ApiError("operation_conflict")


@router.post("/approvals/{approval_id}/{operation}", dependencies=WRITE)
def decide(
    approval_id: int,
    operation: Literal[
        "approve", "reject", "cancel", "reschedule", "expedite", "confirm"
    ],
    body: DecisionInput,
    request: Request,
    auth: Auth,
    user: Staff,
):
    if operation in {"approve", "reject"}:
        with auth.connect() as connection:
            granted = workspace.permissions(connection, user)
            if approval_id not in {
                item["id"]
                for item in workspace._approvals(
                    connection, user, granted, auth.clock()
                )
            }:
                raise ApiError("forbidden")
    if operation in {"expedite", "confirm"}:
        require_super(user)
    service = action_service(
        request, auth, user, body, hardware=operation == "expedite"
    )
    actor = Actor("staff", user["id"])
    try:
        with approval_runtime() as cache:
            runtime = g.approval_service(service, cache)
            if operation in {"approve", "reject"}:

                def module_edit(unit, reviewer, row):
                    grants = g.current_grants(unit, reviewer["id"])
                    return any(
                        table == row["target_type"]
                        and workspace.allowed(reviewer, grants, module, write=True)
                        for module, table, _ in workspace.SEARCH_FIELDS
                    )

                row = runtime.approve(
                    actor,
                    approval_id,
                    module_edit=module_edit,
                    reauthenticated=True,
                    reject_reason=body.reason if operation == "reject" else None,
                )
            elif operation == "expedite":
                row = runtime.expedite(
                    actor, approval_id, hardware_verified=True, reason=body.reason
                )
            elif operation == "reschedule":
                row = runtime.reschedule(
                    actor,
                    approval_id,
                    scheduled_at=body.scheduled_at,
                    reason=body.reason,
                    reauthenticated=True,
                )
            elif operation == "confirm":
                row = runtime.confirm_held(actor, approval_id, reason=body.reason)
            else:
                row = runtime.cancel(actor, approval_id, reason=body.reason)
    except (PermissionError, LookupError, ValueError, WriteConflict) as error:
        raise approval_error(error) from error
    return {"id": row["id"], "status": row["status"]}
