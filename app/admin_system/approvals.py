import logging
from collections.abc import Callable
from dataclasses import asdict
from datetime import timedelta

from sqlalchemy import and_, or_, select, text

from app.admin_system.approval_policy import (
    LOCKED,
    LOCKED_COOLDOWN_FLOOR,
    Request,
    Rule,
    can_approve,
    can_cancel,
    can_expedite,
    execute_at,
    required_approval,
    validate_schedule,
)
from app.core.emergency import EmergencyStop, lock_emergency
from app.core.service import Actor, ServiceLayer, WriteUnit

PENDING_TTL = timedelta(hours=72)
OVERDUE_GRACE = timedelta(hours=1)
REMINDER_HOURS = (24, 1)
WAITING = ("approved", "cooling_off", "scheduled")
FREEZE = "staff.freeze"
UNFREEZE = "staff.unfreeze"
RELEASE = "emergency_stop.release"
RULE_UPDATE = "approval_rule.update"
COOLDOWN_KEY = "locked_cooldown_minutes"


class ApprovalService:
    def __init__(
        self,
        service: ServiceLayer,
        emergency: EmergencyStop,
        handlers: dict[str, Callable[[WriteUnit, dict], bool | str | None]]
        | None = None,
    ):
        self.service = service
        self.emergency = emergency
        self.handlers = handlers or {}
        self.approvals = service.tables["approvals"]
        self.rules = service.tables["approval_rules"]
        self.staff = service.tables["staff"]

    def _row(self, unit, approval_id):
        approval = unit.record(self.approvals, approval_id, lock=True)
        if approval is None:
            raise LookupError("Approval not found")
        return approval

    @staticmethod
    def _is_super(staff):
        return staff["level"] == "super_admin"

    def _employee(self, unit, actor, *, lock=True):
        if actor.kind != "staff" or actor.record_id is None:
            raise PermissionError("An active employee is required")
        if lock:
            employee = unit.record(self.staff, actor.record_id, lock=True)
        else:
            columns = self.staff.c
            employee = (
                unit.connection.execute(
                    select(
                        columns.id, columns.level, columns.status, columns.deleted_at
                    ).where(columns.id == actor.record_id)
                )
                .mappings()
                .one_or_none()
            )
        if (
            not employee
            or employee["status"] != "active"
            or employee["deleted_at"] is not None
        ):
            raise PermissionError("An active employee is required")
        return employee

    def _change(self, unit, row, **values):
        if "status" in values:
            unit.trace_result = {
                "executed": "applied",
                "rejected": "rejected",
                "cancelled": "abandoned",
                "void": "abandoned",
                "held": "blocked",
            }.get(values["status"], "in_progress")
        return unit.change(self.approvals, row["id"], row["version"], values)

    def _cooldown(self, unit):
        table = self.service.tables["settings"]
        value = unit.connection.execute(
            select(table.c.value).where(table.c.setting_key == COOLDOWN_KEY)
        ).scalar_one_or_none()
        if value is None:
            return LOCKED_COOLDOWN_FLOOR
        if type(value) is not int or value < LOCKED_COOLDOWN_FLOOR:
            raise ValueError("Invalid locked cooldown")
        return value

    def _rules_for(self, unit, action):
        if action in LOCKED:
            return []
        rows = unit.connection.execute(
            select(self.rules)
            .where(
                self.rules.c.operation_key == action,
                self.rules.c.status == "active",
                self.rules.c.deleted_at.is_(None),
            )
            .order_by(self.rules.c.id)
        ).mappings()
        return [
            Rule(
                action,
                row["approval_method"],
                row["priority"],
                row["conditions"],
                row["reviewer_role"],
                row["cooldown_minutes"],
                (row["requirements"] or {}).get("reason_required", True),
                (row["requirements"] or {}).get("reauth_required", True),
                row["id"],
            )
            for row in rows
        ]

    def _target_version(self, unit, name, record_id):
        table = self.service.tables.get(name)
        if table is None or name in {"operations", "change_history", "approvals"}:
            raise ValueError("Invalid approval target")
        row = unit.record(table, record_id, lock=True)
        if row is None:
            raise LookupError("Approval target not found")
        return row["version"]

    def _submit(
        self,
        unit,
        actor,
        action,
        payload,
        *,
        scheduled_at,
        target,
        count,
        change_pct,
        impacts,
        reauthenticated,
    ):
        employee = self._employee(unit, actor)
        request = Request(
            action,
            actor.record_id,
            self._is_super(employee),
            employee["department"],
            count,
            change_pct,
        )
        validate_schedule(unit.now, scheduled_at)
        if action in LOCKED | {FREEZE, UNFREEZE} and not request.requester_is_super:
            raise PermissionError("A super administrator must initiate this operation")
        if action in {FREEZE, UNFREEZE}:
            if (
                scheduled_at is not None
                or target is None
                or target[0] != "staff"
                or target[1] == actor.record_id
            ):
                raise ValueError(
                    "A different super administrator is required as the immediate target"
                )
            subject = unit.record(self.staff, target[1], lock=True)
            required_status = "active" if action == FREEZE else "frozen"
            if (
                not subject
                or not self._is_super(subject)
                or subject["status"] != required_status
            ):
                raise ValueError("The target account is not in the required state")
            rule = Rule(action, "two_super_admins", reauth_required=False)
        else:
            rule = required_approval(
                request,
                self._rules_for(unit, action),
                locked_cooldown=self._cooldown(unit),
            )
        if rule.reason_required and not unit.reason:
            raise ValueError("A reason is required")
        if rule.mode == "none" and rule.reauth_required and not reauthenticated:
            raise PermissionError("Fresh authentication is required")
        name, record_id = target if target else ("system", None)
        version = (
            self._target_version(unit, name, record_id)
            if record_id is not None
            else None
        )
        approved_at = unit.now if rule.mode == "none" else None
        due = execute_at(rule, approved_at, scheduled_at) if approved_at else None
        unit.trace_result = "in_progress"
        return unit.create(
            self.approvals,
            {
                "operation_key": action,
                "applicant_id": actor.record_id,
                "target_type": name,
                "target_id": record_id,
                "target_version": version,
                "details": {
                    "rule": asdict(rule),
                    "payload": payload,
                    "request": asdict(request),
                },
                "impacts": impacts,
                "reason": unit.reason,
                "rule_id": rule.id,
                "scheduled_for": scheduled_at,
                "status": self._waiting_status(due, unit.now, rule, approved_at)
                if due
                else "pending",
                "approved_at": approved_at,
                "execute_after": due,
            },
        )

    def submit(
        self,
        actor: Actor,
        action: str,
        payload: dict,
        *,
        reason=None,
        target=None,
        scheduled_at=None,
        count=1,
        change_pct=0.0,
        impacts=None,
        reauthenticated=False,
    ):
        with self.service.transaction(actor, "approval.submit", reason=reason) as unit:
            return self._submit(
                unit,
                actor,
                action,
                payload,
                scheduled_at=scheduled_at,
                target=target,
                count=count,
                change_pct=change_pct,
                impacts=impacts,
                reauthenticated=reauthenticated,
            )

    @staticmethod
    def _waiting_status(due, now, rule, approved_at):
        if due <= now:
            return "approved"
        if now < approved_at + timedelta(minutes=rule.cooldown_minutes):
            return "cooling_off"
        return "scheduled"

    def _notify(self, unit, approval_id, event):
        unit.create(
            self.service.tables["alerts"],
            {
                "type": "approval",
                "severity": "important",
                "content": f"Approval {approval_id}: {event}",
                "status": "open",
            },
        )

    def _hold(self, unit, row, reason):
        result = self._change(unit, row, status="held", held_reason=reason)
        self._notify(unit, row["id"], reason)
        return result

    def approve(
        self,
        actor: Actor,
        approval_id: int,
        *,
        roles: set[str] | None = None,
        module_edit=False,
        reauthenticated=False,
        reject_reason=None,
    ):
        if reject_reason is not None and not reject_reason.strip():
            raise ValueError("A rejection reason is required")
        action = "approval.reject" if reject_reason is not None else "approval.approve"
        with self.service.transaction(actor, action, reason=reject_reason) as unit:
            lock_emergency(unit.connection)
            row = self._row(unit, approval_id)
            reviewer = self._employee(unit, actor)
            if row["status"] != "pending":
                raise ValueError("Only pending applications can be approved")
            if unit.now >= row["created_at"] + PENDING_TTL:
                return self._change(unit, row, status="void")
            applicant = self._employee(unit, Actor("staff", row["applicant_id"]))
            rule = Rule(**row["details"]["rule"])
            request = Request(**row["details"]["request"])
            if not can_approve(
                rule,
                request,
                reviewer_id=actor.record_id,
                reviewer_is_super=self._is_super(reviewer),
                reviewer_roles=roles or {reviewer["level"]},
                is_supervisor=applicant["supervisor_id"] == actor.record_id,
                can_edit_module=module_edit(unit, reviewer, row)
                if callable(module_edit)
                else module_edit,
            ):
                raise PermissionError("Reviewer is not eligible")
            if row["operation_key"] in LOCKED and not self._is_super(applicant):
                raise PermissionError("Applicant is no longer a super administrator")
            if (
                row["operation_key"] in {FREEZE, UNFREEZE}
                and row["target_id"] == actor.record_id
            ):
                raise PermissionError(
                    "The target account cannot approve this application"
                )
            if rule.reauth_required and not reauthenticated:
                raise PermissionError("Fresh authentication is required")
            if reject_reason is not None:
                unit.trace_result = "rejected"
                self._notify(unit, approval_id, "rejected")
                return self._change(
                    unit,
                    row,
                    status="rejected",
                    reviewer_id=actor.record_id,
                    cancel_reason=reject_reason.strip(),
                )
            due = execute_at(rule, unit.now, row["scheduled_for"])
            if row["operation_key"] in LOCKED:
                due = max(due, unit.now + timedelta(minutes=self._cooldown(unit)))
            approved = self._change(
                unit,
                row,
                reviewer_id=actor.record_id,
                approved_at=unit.now,
                execute_after=due,
                status=self._waiting_status(due, unit.now, rule, unit.now),
            )
            if row["operation_key"] in {FREEZE, UNFREEZE}:
                return self._execute_freeze(unit, approved)
            return approved

    def _execute_freeze(self, unit, row):
        account = unit.record(self.staff, row["target_id"], lock=True)
        if not account or account["version"] != row["target_version"]:
            return self._hold(unit, row, "target_changed")
        frozen = row["operation_key"] == FREEZE
        unit.change(
            self.staff,
            account["id"],
            account["version"],
            {
                "status": "frozen" if frozen else "active",
                "frozen_by": unit.actor.record_id if frozen else None,
                "frozen_reason": row["reason"] if frozen else None,
            },
        )
        if frozen:
            for statement in (
                "DELETE FROM admin_sessions WHERE staff_id=:staff",
                "DELETE FROM admin_challenges WHERE staff_id=:staff",
                "DELETE FROM admin_devices WHERE staff_id=:staff",
            ):
                unit.connection.execute(text(statement), {"staff": account["id"]})
        self._notify(
            unit, row["id"], "account_frozen" if frozen else "account_unfrozen"
        )
        return self._change(unit, row, status="executed", executed_at=unit.now)

    def cancel(self, actor: Actor, approval_id: int, *, reason: str):
        if not reason.strip():
            raise ValueError("A cancellation reason is required")
        with self.service.transaction(actor, "approval.cancel", reason=reason) as unit:
            lock_emergency(unit.connection)
            row = self._row(unit, approval_id)
            employee = self._employee(unit, actor)
            if row["status"] not in ("pending", *WAITING, "held"):
                raise ValueError("This approval cannot be cancelled")
            if row["status"] == "pending" and row["applicant_id"] != actor.record_id:
                raise PermissionError(
                    "Only the applicant can withdraw a pending approval"
                )
            if not can_cancel(
                canceller_is_super=self._is_super(employee),
                canceller_id=actor.record_id,
                requester_id=row["applicant_id"],
                target_staff_id=row["target_id"]
                if row["target_type"] == "staff"
                else None,
            ):
                raise PermissionError("This employee cannot cancel the approval")
            unit.trace_result = "abandoned"
            self._notify(unit, approval_id, "cancelled")
            return self._change(
                unit,
                row,
                status="cancelled",
                cancelled_by=actor.record_id,
                cancel_reason=reason.strip(),
            )

    def reschedule(
        self,
        actor: Actor,
        approval_id: int,
        *,
        scheduled_at,
        reason: str,
        reauthenticated=False,
    ):
        if not reason.strip():
            raise ValueError("A rescheduling reason is required")
        with self.service.transaction(
            actor, "approval.reschedule", reason=reason
        ) as unit:
            lock_emergency(unit.connection)
            row = self._row(unit, approval_id)
            if row["applicant_id"] != actor.record_id or row["status"] not in (
                "pending",
                *WAITING,
            ):
                raise PermissionError(
                    "Only the applicant can resubmit a waiting request"
                )
            if row["target_type"] == "staff" and row["target_id"] == actor.record_id:
                raise PermissionError(
                    "The target account cannot cancel this application"
                )
            if row["operation_key"] in {FREEZE, UNFREEZE}:
                raise ValueError("This operation cannot be scheduled")
            request = row["details"]["request"]
            target = (
                (row["target_type"], row["target_id"])
                if row["target_id"] is not None
                else None
            )
            self._change(
                unit,
                row,
                status="cancelled",
                cancelled_by=actor.record_id,
                cancel_reason=reason.strip(),
            )
            self._notify(unit, approval_id, "schedule_changed")
            return self._submit(
                unit,
                actor,
                row["operation_key"],
                row["details"]["payload"],
                scheduled_at=scheduled_at,
                target=target,
                count=request["count"],
                change_pct=request["change_pct"],
                impacts=row["impacts"],
                reauthenticated=reauthenticated,
            )

    def _apply_rule_update(self, unit, payload):
        if "locked_cooldown_minutes" in payload:
            minutes = payload["locked_cooldown_minutes"]
            if type(minutes) is not int or minutes < self._cooldown(unit):
                raise ValueError("Locked cooldown can only increase")
            table = self.service.tables["settings"]
            values = {
                "value": minutes,
                "modified_by": unit.actor.record_id,
                "modified_at": unit.now,
            }
            row = unit.connection.execute(
                select(table.c.id, table.c.version).where(
                    table.c.setting_key == COOLDOWN_KEY
                )
            ).one_or_none()
            if row:
                unit.change(table, row.id, row.version, values)
            else:
                unit.create(table, {"setting_key": COOLDOWN_KEY, **values})
            return
        rule = Rule(**payload["rule"])
        if rule.action in LOCKED | {FREEZE, UNFREEZE}:
            raise ValueError("Fixed rules cannot be edited")
        values = {
            "operation_key": rule.action,
            "approval_method": rule.mode,
            "priority": rule.priority,
            "conditions": rule.when,
            "reviewer_role": rule.approver_role,
            "cooldown_minutes": rule.cooldown_minutes,
            "status": payload.get("status", "active"),
            "requirements": {
                "reason_required": rule.reason_required,
                "reauth_required": rule.reauth_required,
            },
        }
        if rule.id is None:
            unit.create(self.rules, values)
        else:
            unit.change(self.rules, rule.id, payload["rule_version"], values)

    def _execute(self, unit, row, *, early=False, confirmed=False):
        if row["operation_key"] in {FREEZE, UNFREEZE}:
            raise ValueError("Account freeze requires direct approval")
        if row["status"] == "held":
            if not confirmed or row["held_reason"] not in {"emergency_stop", "overdue"}:
                return row
        elif row["status"] not in WAITING:
            return row
        due = row["execute_after"]
        if row["operation_key"] in LOCKED:
            due = max(due, row["approved_at"] + timedelta(minutes=self._cooldown(unit)))
        if not early and unit.now < due:
            return row
        if (
            self.emergency.database_status(unit.connection)
            and row["operation_key"] != RELEASE
        ):
            if early:
                raise PermissionError("Emergency stop prevents expedited execution")
            return (
                row
                if row["held_reason"] == "emergency_stop"
                else self._hold(unit, row, "emergency_stop")
            )
        if not early and not confirmed and unit.now - due > OVERDUE_GRACE:
            return self._hold(unit, row, "overdue")
        action = row["operation_key"]
        if action not in {RELEASE, RULE_UPDATE} and action not in self.handlers:
            return row
        try:
            applicant = self._employee(
                unit, Actor("staff", row["applicant_id"]), lock=False
            )
            if row["reviewer_id"] is not None:
                reviewer = self._employee(
                    unit, Actor("staff", row["reviewer_id"]), lock=False
                )
                if row["operation_key"] in LOCKED and not (
                    self._is_super(applicant) and self._is_super(reviewer)
                ):
                    return self._hold(unit, row, "approval_authority_changed")
        except PermissionError:
            return self._hold(unit, row, "approval_authority_changed")
        if row["target_id"] is not None:
            try:
                actual = self._target_version(
                    unit, row["target_type"], row["target_id"]
                )
            except LookupError:
                actual = None
            if actual != row["target_version"]:
                return self._hold(unit, row, "target_changed")

        if action == RELEASE:
            self.emergency._write(unit, False)
        elif action == RULE_UPDATE:
            payload = row["details"]["payload"]
            if payload.get(
                "locked_cooldown_minutes", self._cooldown(unit)
            ) < self._cooldown(unit):
                return self._hold(unit, row, "target_changed")
            if payload.get("rule", {}).get("id") is not None and (
                row["target_type"],
                row["target_id"],
                row["target_version"],
            ) != ("approval_rules", payload["rule"]["id"], payload.get("rule_version")):
                raise ValueError(
                    "An existing rule must be the versioned approval target"
                )
            self._apply_rule_update(unit, payload)
        else:
            outcome = self.handlers[action](unit, row)
            if isinstance(outcome, str):
                return self._hold(unit, row, outcome)
            if outcome is False:
                return self._hold(unit, row, "approval_authority_changed")
        if action == RELEASE or early:
            self._notify(
                unit, row["id"], "expedited" if early else "emergency_released"
            )
        return self._change(
            unit, row, status="executed", held_reason=None, executed_at=unit.now
        )

    def execute_due(self, approval_id: int):
        actor = Actor("system")
        with self.service.transaction(actor, "approval.execute") as unit:
            lock_emergency(unit.connection)
            row = self._row(unit, approval_id)
            result = self._execute(unit, row)
        if result["operation_key"] == RELEASE and result["status"] == "executed":
            self.emergency.sync_cache()
        return result

    def confirm_held(self, actor: Actor, approval_id: int, *, reason: str):
        if not reason.strip():
            raise ValueError("A confirmation reason is required")
        with self.service.transaction(actor, "approval.confirm", reason=reason) as unit:
            lock_emergency(unit.connection)
            row = self._row(unit, approval_id)
            if not self._is_super(self._employee(unit, actor)):
                raise PermissionError("A super administrator must confirm held work")
            if row["status"] != "held":
                raise ValueError("Approval is not held")
            result = self._execute(unit, row, confirmed=True)
        if result["operation_key"] == RELEASE and result["status"] == "executed":
            self.emergency.sync_cache()
        return result

    def expedite(
        self, actor: Actor, approval_id: int, *, hardware_verified: bool, reason: str
    ):
        if not reason.strip() or not hardware_verified:
            raise PermissionError(
                "A reason and fresh hardware verification are required"
            )
        with self.service.transaction(
            actor, "approval.expedite", reason=reason
        ) as unit:
            lock_emergency(unit.connection)
            row = self._row(unit, approval_id)
            employee = self._employee(unit, actor)
            if row["status"] not in WAITING or not can_expedite(
                expediter_id=actor.record_id,
                expediter_is_super=self._is_super(employee),
                requester_id=row["applicant_id"],
                approver_id=row["reviewer_id"],
            ):
                raise PermissionError("A third active super administrator is required")
            result = self._execute(unit, row, early=True)
            if result["status"] == "executed":
                result = self._change(
                    unit,
                    result,
                    expedited_by=actor.record_id,
                    expedite_reason=reason.strip(),
                )
        if result["operation_key"] == RELEASE and result["status"] == "executed":
            self.emergency.sync_cache()
        return result

    def _remind_or_expire(self, approval_id):
        with self.service.transaction(Actor("system"), "approval.remind") as unit:
            row = self._row(unit, approval_id)
            if (
                row["status"] == "pending"
                and unit.now >= row["created_at"] + PENDING_TTL
            ):
                self._change(unit, row, status="void")
                return
            if row["status"] not in WAITING or row["execute_after"] <= unit.now:
                return
            sent = set(row["reminders_sent"])
            remaining = row["execute_after"] - unit.now
            newly_due = {
                hours for hours in REMINDER_HOURS if remaining <= timedelta(hours=hours)
            } - sent
            if newly_due:
                self._notify(unit, approval_id, f"reminder_{min(newly_due)}h")
                self._change(unit, row, reminders_sent=sorted(sent | newly_due))

    def run_jobs(self):
        now = self.service.clock()
        table = self.approvals
        with self.service.engine.connect() as connection:
            rows = connection.execute(
                select(table.c.id, table.c.execute_after).where(
                    or_(
                        and_(
                            table.c.status == "pending",
                            table.c.created_at <= now - PENDING_TTL,
                        ),
                        and_(
                            table.c.status.in_(WAITING),
                            table.c.execute_after <= now + timedelta(hours=24),
                        ),
                    )
                )
            ).all()
        for approval_id, due in rows:
            try:
                if due is not None and due <= now:
                    self.execute_due(approval_id)
                else:
                    self._remind_or_expire(approval_id)
            except Exception:
                logging.getLogger(__name__).exception("approval.job_failed")
