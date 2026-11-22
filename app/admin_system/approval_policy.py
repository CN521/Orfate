from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

# Volume 5 §3.4.
LOCKED = frozenset(
    {
        "approval_rule.update",
        "permission_rule.update",
        "super_admin.appoint",
        "grant.field_birth",
        "grant.sensitive_action",
        "system.rollback",
        "key.master_rotate",
    }
)
LOCKED_COOLDOWN_FLOOR = 10
MAX_SCHEDULE_DAYS = 90
MODES = frozenset({"none", "supervisor", "role", "two_person", "two_super_admins"})


@dataclass(frozen=True)
class Rule:
    action: str
    mode: str
    priority: int = 0
    when: dict = field(default_factory=dict)
    approver_role: str | None = None
    cooldown_minutes: int = 0
    reason_required: bool = True
    reauth_required: bool = True
    id: int | None = None

    def __post_init__(self):
        if self.mode not in MODES or self.cooldown_minutes < 0:
            raise ValueError("Invalid approval mode or cooldown")
        if self.mode == "role" and not self.approver_role:
            raise ValueError("A reviewer role is required")
        if set(self.when) - {
            "min_count",
            "min_change_pct",
            "above_change_pct",
            "departments",
        }:
            raise ValueError("Unknown approval condition")


@dataclass(frozen=True)
class Request:
    action: str
    requester_id: int
    requester_is_super: bool
    department: str | None = None
    count: int = 1
    change_pct: float = 0.0


def _matches(rule: Rule, request: Request) -> bool:
    conditions = rule.when
    return (
        request.count >= conditions.get("min_count", 0)
        and abs(request.change_pct) >= conditions.get("min_change_pct", 0)
        and (
            "above_change_pct" not in conditions
            or abs(request.change_pct) > conditions["above_change_pct"]
        )
        and (
            "departments" not in conditions
            or request.department in conditions["departments"]
        )
    )


def required_approval(
    request: Request, rules: list[Rule], *, locked_cooldown: int = LOCKED_COOLDOWN_FLOOR
) -> Rule:
    if request.action in LOCKED:
        if locked_cooldown < LOCKED_COOLDOWN_FLOOR:
            raise ValueError("Locked cooldown must be at least ten minutes")
        return Rule(
            request.action, "two_super_admins", cooldown_minutes=locked_cooldown
        )
    if request.action == "emergency_stop.release" or (
        request.action == "price.bulk_update" and not request.requester_is_super
    ):
        fallback = Rule(request.action, "role", approver_role="super_admin")
    elif request.action in {"price.update", "product.publish"}:
        fallback = Rule(request.action, "none")
    else:
        fallback = Rule(request.action, "supervisor")
    matched = (
        rule
        for rule in rules
        if rule.action == request.action and _matches(rule, request)
    )
    rule = max(matched, key=lambda item: item.priority, default=fallback)
    if rule.mode == "supervisor" and request.requester_is_super:
        return replace(rule, mode="two_super_admins", approver_role=None)
    return rule


def can_approve(
    rule: Rule,
    request: Request,
    *,
    reviewer_id: int,
    reviewer_is_super: bool,
    reviewer_roles: set[str],
    is_supervisor: bool,
    can_edit_module: bool,
) -> bool:
    if reviewer_id == request.requester_id:
        return False
    match rule.mode:
        case "supervisor":
            return is_supervisor or reviewer_is_super
        case "role":
            return rule.approver_role in reviewer_roles or reviewer_is_super
        case "two_person":
            return can_edit_module
        case "two_super_admins":
            return reviewer_is_super
        case _:
            return False


def validate_schedule(now: datetime, scheduled_at: datetime | None) -> None:
    if scheduled_at is None:
        return
    if scheduled_at.tzinfo is None or scheduled_at.utcoffset() is None:
        raise ValueError("Scheduled time requires a timezone")
    if scheduled_at > now + timedelta(days=MAX_SCHEDULE_DAYS):
        raise ValueError("Scheduled time exceeds ninety days")


def execute_at(
    rule: Rule, approved_at: datetime, scheduled_at: datetime | None
) -> datetime:
    validate_schedule(approved_at, scheduled_at)
    earliest = approved_at + timedelta(minutes=rule.cooldown_minutes)
    return max(earliest, scheduled_at) if scheduled_at is not None else earliest


def can_cancel(
    *,
    canceller_is_super: bool,
    canceller_id: int,
    requester_id: int,
    target_staff_id: int | None,
) -> bool:
    return canceller_id != target_staff_id and (
        canceller_is_super or canceller_id == requester_id
    )


def can_expedite(
    *,
    expediter_id: int,
    expediter_is_super: bool,
    requester_id: int,
    approver_id: int | None,
) -> bool:
    return (
        approver_id is not None
        and expediter_is_super
        and expediter_id not in (requester_id, approver_id)
    )
