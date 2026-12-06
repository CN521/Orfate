import json
import re
from datetime import timedelta
from pathlib import Path

from tools.preflight.report import measured, result, timestamp

DIRECTORY = Path(__file__).resolve().parent
BASELINE = json.loads(
    (DIRECTORY / "runtime_baseline.json").read_text(encoding="utf-8-sig")
)
EVIDENCE_CHECKS = (
    "configuration.runtime",
    "security.public_routes",
    "security.perimeter",
    "security.secrets",
    "security.repository_scan",
    "backup.object_lock",
    "backup.recovery_drill",
)
PUBLIC_PATHS = frozenset(("/proxy/v1/*", "/webhooks/shopify"))
PRIVATE_HTTP = ("/", "/admin/v1", "/intake/v1", "/healthz", "/openapi.json")
SIGNATURE_HTTP = ("/proxy/v1/me", "/webhooks/shopify")
SECRET_GROUPS = (
    "storefront",
    "admin",
    "intake",
    "worker",
    "beat",
    "migration",
    "backup",
)
SECRET_KEYS = {
    "storefront": (
        "ORFATE_STOREFRONT_DATABASE_URL",
        "ORFATE_SHOPIFY_APP_PROXY_SECRET",
        "ORFATE_SHOPIFY_WEBHOOK_SECRET",
        "ORFATE_CELERY_BROKER_URL",
    ),
    "admin": (
        "ORFATE_ADMIN_DATABASE_URL",
        "ORFATE_ADMIN_MFA_KEY",
        "ORFATE_ADMIN_SNAPSHOT_KEYS",
        "ORFATE_ADMIN_LOOKUP_KEY",
        "ORFATE_ADMIN_SUPPLIER_KEYS",
        "ORFATE_CELERY_BROKER_URL",
    ),
    "intake": ("ORFATE_INTAKE_DATABASE_URL", "ORFATE_ADMIN_SNAPSHOT_KEYS"),
    "worker": (
        "ORFATE_WORKER_DATABASE_URL",
        "ORFATE_CELERY_BROKER_URL",
        "ORFATE_ADMIN_SNAPSHOT_KEYS",
        "ORFATE_SHOPIFY_CLIENT_ID",
        "ORFATE_SHOPIFY_CLIENT_SECRET",
        "ORFATE_SHOPIFY_MIRROR_KEYS",
    ),
    "beat": ("ORFATE_CELERY_BROKER_URL",),
    "migration": ("ORFATE_DATABASE_URL",),
    "backup": (
        "ORFATE_BACKUP_DATABASE_URI",
        "ORFATE_BACKUP_REPORT_DSN",
        "ORFATE_OFFSITE_ACCESS_KEY_ID",
        "ORFATE_OFFSITE_SECRET_ACCESS_KEY",
    ),
}
SENSITIVE_NAME = re.compile(
    r"(?:^|_)(?:SECRET|PASSWORD|TOKEN|KEYS?|DSN)(?:_|$)|DATABASE_(?:URL|URI)$|BROKER_URL$",
    re.IGNORECASE,
)
NON_SECRET_ENV_NAMES = frozenset(("ORFATE_ADMIN_DATA_KEY_ARN",))
RECOVERY_CHECKS = ("database", "media", "services", "decrypted_fields", "smoke_tests")


def mapping(value):
    return value if isinstance(value, dict) else {}


def rows(value):
    if isinstance(value, list) and all(isinstance(item, dict) for item in value):
        return value
    return []


def number(value):
    return type(value) in (int, float)


def runtime(values):
    missing = sorted(set(BASELINE) - set(values))
    changed = []
    for key, (expected, source) in BASELINE.items():
        if key not in values:
            continue
        actual = values[key]
        correct_type = (
            type(actual) is bool if type(expected) is bool else number(actual)
        )
        if not correct_type or actual != expected:
            item = {"parameter": key, "expected": expected, "source": source}
            changed.append(item)
    return result(
        "configuration.runtime",
        "fail" if changed else "unverified" if missing else "pass",
        compared=len(BASELINE) - len(missing),
        missing=missing,
        differences=changed,
    )


def fixed_404(actions):
    return (
        len(actions) == 1
        and actions[0].get("Type") == "fixed-response"
        and (mapping(actions[0].get("FixedResponseConfig")).get("StatusCode") == "404")
    )


def exact_targets(action, expected):
    direct = action.get("TargetGroupArn")
    group_cfg = action.get("ForwardConfig")
    groups = [
        item.get("TargetGroupArn")
        for item in rows(mapping(group_cfg).get("TargetGroups"))
    ]
    return (direct is None or direct == expected) and (
        groups == [expected] if group_cfg is not None else direct == expected
    )


def routes(value):
    listeners = rows(value.get("listeners"))
    target = value.get("storefront_target_arn")
    if not listeners or not isinstance(target, str) or not target.startswith("arn:"):
        return result(
            "security.public_routes", "unverified", reason="listener_inventory_required"
        )
    unexpected = 0
    paths = set()
    if len(listeners) != 1:
        unexpected += 1
    for entry in listeners:
        listener = mapping(entry.get("listener"))
        if (
            listener.get("Port") != 443
            or listener.get("Protocol") != "HTTPS"
            or not fixed_404(rows(listener.get("DefaultActions")))
        ):
            unexpected += 1
        rules = rows(entry.get("rules"))
        if len([rule for rule in rules if rule.get("IsDefault") is True]) != 1:
            unexpected += 1
        for rule in rules:
            actions = rows(rule.get("Actions"))
            if rule.get("IsDefault") is True:
                unexpected += not fixed_404(actions)
                continue
            conditions = rows(rule.get("Conditions"))
            if (
                len(conditions) != 1
                or conditions[0].get("Field") != "path-pattern"
                or rule.get("Transforms")
                or len(actions) != 1
                or actions[0].get("Type") != "forward"
                or not exact_targets(actions[0], target)
            ):
                unexpected += 1
                continue
            settings = mapping(conditions[0].get("PathPatternConfig"))
            matches = settings.get("Values", conditions[0].get("Values", []))
            if (
                settings.get("RegexValues")
                or conditions[0].get("RegexValues")
                or not isinstance(matches, list)
                or not matches
                or any(
                    not isinstance(item, str) or item not in PUBLIC_PATHS
                    for item in matches
                )
            ):
                unexpected += 1
            else:
                paths.update(matches)
    unexpected += len(PUBLIC_PATHS - paths)
    return measured("security.public_routes", unexpected, allowed_paths=len(paths))


def perimeter(value):
    groups = rows(value.get("security_groups"))
    inventory = mapping(value.get("perimeter_review"))
    probes = mapping(value.get("public_probes"))
    if (
        not groups
        or inventory.get("completed") is not True
        or any(path not in probes for path in PRIVATE_HTTP + SIGNATURE_HTTP)
        or type(inventory.get("other_public_services")) is not int
    ):
        return result(
            "security.perimeter",
            "unverified",
            reason="scope_and_probe_evidence_required",
        )
    rules = [rule for group in groups for rule in rows(group.get("IpPermissions"))]
    issues = int(not rules) + int(inventory["other_public_services"] != 0)
    issues += sum(
        rule.get("IpProtocol") not in ("tcp", "6")
        or rule.get("FromPort") != 443
        or rule.get("ToPort") != 443
        for rule in rules
    )
    issues += sum(probes[path] != 404 for path in PRIVATE_HTTP)
    issues += sum(probes[path] not in (401, 403) for path in SIGNATURE_HTTP)
    return measured("security.perimeter", issues)


def secret_metadata(items):
    if not items:
        return result(
            "security.secrets", "unverified", reason="secret_version_metadata_required"
        )
    failed, missing, arns = [], [], []
    for name in SECRET_GROUPS:
        if name not in items:
            missing.append(name)
            continue
        entry = mapping(items[name])
        injection = mapping(entry.get("injection"))
        plain = injection.get("environment_names")
        if (
            not isinstance(plain, list)
            or not all(isinstance(key, str) for key in plain)
            or not isinstance(injection.get("secrets"), list)
        ):
            missing.append(name)
            continue
        describe = mapping(entry.get("describe"))
        listed = mapping(entry.get("list_versions"))
        arn = describe.get("ARN")
        current = sum(
            "AWSCURRENT" in item.get("VersionStages", [])
            for item in rows(listed.get("Versions"))
            if isinstance(item.get("VersionStages"), list)
        )
        bindings = {
            pair["name"]: pair.get("valueFrom")
            for pair in rows(injection["secrets"])
            if isinstance(pair.get("name"), str)
        }
        if (
            not isinstance(arn, str)
            or not arn.startswith("arn:")
            or listed.get("ARN") != arn
            or entry.get("configured_arn") != arn
            or describe.get("DeletedDate")
            or listed.get("NextToken")
            or current != 1
            or any(
                (key not in NON_SECRET_ENV_NAMES and SENSITIVE_NAME.search(key))
                or key in SECRET_KEYS[name]
                for key in plain
            )
            or any(
                not isinstance(bindings.get(key), str)
                or not bindings[key].startswith(arn + ":" + key + ":")
                for key in SECRET_KEYS[name]
            )
        ):
            failed.append(name)
        else:
            arns.append(arn)
    issues = len(failed) + len(arns) - len(set(arns))
    return result(
        "security.secrets",
        "fail" if issues else "unverified" if missing else "pass",
        issues=issues,
        references=failed + missing,
    )


def repository_scan(value, revision):
    if (
        not value
        or value.get("revision") != revision
        or value.get("tool") != "gitleaks"
        or value.get("scope") != "git_history"
    ):
        return result(
            "security.repository_scan",
            "unverified",
            reason="matching_history_scan_required",
        )
    findings = value.get("findings")
    if type(findings) is not int or findings < 0:
        return result(
            "security.repository_scan", "unverified", reason="scan_result_required"
        )
    return measured("security.repository_scan", findings)


def object_lock(value, now):
    config = mapping(mapping(value.get("bucket")).get("ObjectLockConfiguration"))
    if not config or "database" not in value or "media" not in value:
        return result(
            "backup.object_lock",
            "unverified",
            reason="bucket_and_object_metadata_required",
        )
    issues = int(config.get("ObjectLockEnabled") != "Enabled")
    for kind in ("database", "media"):
        entry = mapping(value[kind])
        head = mapping(entry.get("head"))
        uploaded = timestamp(head.get("LastModified"))
        retain = timestamp(head.get("ObjectLockRetainUntilDate"))
        tier = entry.get("retention_class")
        days = (
            {"daily": 30, "monthly": 365, "media": 730}.get(tier)
            if isinstance(tier, str)
            else None
        )
        # Permit one hour's difference between the job's clock and object publication.
        valid = (
            uploaded is not None
            and retain is not None
            and days is not None
            and (
                now - timedelta(hours=26) <= uploaded <= now
                and retain >= uploaded + timedelta(days=days, hours=-1)
                and retain > now
            )
        )
        issues += not (
            valid
            and (
                tier in ("daily", "monthly") if kind == "database" else tier == "media"
            )
            and head.get("ObjectLockMode") == "COMPLIANCE"
            and type(head.get("ContentLength")) is int
            and head["ContentLength"] > 0
        )
    return measured("backup.object_lock", issues)


def restore(value, now):
    when = timestamp(value.get("completed_at"))
    if when is None or not all(
        key in value for key in ("rpo_seconds", "rto_seconds", "checks")
    ):
        return result(
            "backup.recovery_drill", "unverified", reason="drill_record_required"
        )
    rpo, rto = value["rpo_seconds"], value["rto_seconds"]
    checked = mapping(value.get("checks"))
    issues = (
        int(not now - timedelta(days=92) <= when <= now)
        + int(not number(rpo) or not 0 <= rpo <= 300)
        + int(not number(rto) or not 0 < rto <= 28800)
        + sum(checked.get(key) is not True for key in RECOVERY_CHECKS)
    )
    return measured("backup.recovery_drill", issues)


def evidence_problem(document, environment, revision, now):
    observed = timestamp(document.get("observed_at"))
    if not observed or not now - timedelta(hours=24) <= observed <= now:
        return "fresh_environment_evidence_required"
    if (
        document.get("environment") != environment
        or not revision
        or document.get("revision") != revision
    ):
        return "environment_or_revision_mismatch"
    return None


def evidence_checks(document, environment, revision, now):
    if reason := evidence_problem(document, environment, revision, now):
        return [result(check, "unverified", reason=reason) for check in EVIDENCE_CHECKS]
    network = mapping(document.get("network"))
    return [
        runtime(mapping(document.get("runtime"))),
        routes(network),
        perimeter(network),
        secret_metadata(mapping(document.get("secrets"))),
        repository_scan(mapping(document.get("secret_scan")), revision),
        object_lock(mapping(document.get("offsite")), now),
        restore(mapping(document.get("restore_drill")), now),
    ]
