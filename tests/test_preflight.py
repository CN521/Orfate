import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest

from tools.preflight.database import run_database
from tools.preflight.evidence import BASELINE, SECRET_KEYS, evidence_checks
from tools.preflight.report import timestamp

NOW = datetime(2026, 11, 24, 14, tzinfo=UTC)
REVISION = "b" * 40


def evidence():
    def ago(**values):
        return (NOW - timedelta(**values)).isoformat()

    def head(days):
        return {
            "ContentLength": 100,
            "LastModified": ago(minutes=30),
            "ObjectLockMode": "COMPLIANCE",
            "ObjectLockRetainUntilDate": (
                NOW + timedelta(days=days, minutes=-30)
            ).isoformat(),
        }

    target = "arn:fixture:target"
    deny = [{"Type": "fixed-response", "FixedResponseConfig": {"StatusCode": "404"}}]
    secrets = {}
    for group, keys in SECRET_KEYS.items():
        arn = "arn:fixture:secrets:" + group
        secrets[group] = {
            "configured_arn": arn,
            "describe": {"ARN": arn},
            "list_versions": {
                "ARN": arn,
                "Versions": [{"VersionStages": ["AWSCURRENT"]}],
            },
            "injection": {
                "environment_names": (
                    ["ORFATE_ENVIRONMENT", "ORFATE_ADMIN_DATA_KEY_ARN"]
                    if group in ("admin", "intake", "worker")
                    else ["ORFATE_ENVIRONMENT"]
                ),
                "secrets": [
                    {"name": key, "valueFrom": arn + ":" + key + "::"} for key in keys
                ],
            },
        }
    return {
        "environment": "production",
        "observed_at": ago(minutes=10),
        "revision": REVISION,
        "network": {
            "storefront_target_arn": target,
            "listeners": [
                {
                    "listener": {
                        "Port": 443,
                        "Protocol": "HTTPS",
                        "DefaultActions": deny,
                    },
                    "rules": [
                        {"IsDefault": True, "Actions": deny},
                        {
                            "IsDefault": False,
                            "Actions": [{"Type": "forward", "TargetGroupArn": target}],
                            "Conditions": [
                                {
                                    "Field": "path-pattern",
                                    "PathPatternConfig": {
                                        "Values": ["/proxy/v1/*", "/webhooks/shopify"]
                                    },
                                }
                            ],
                        },
                    ],
                }
            ],
            "security_groups": [
                {
                    "IpPermissions": [
                        {"IpProtocol": "tcp", "FromPort": 443, "ToPort": 443}
                    ]
                }
            ],
            "perimeter_review": {"completed": True, "other_public_services": 0},
            "public_probes": {
                "/": 404,
                "/admin/v1": 404,
                "/intake/v1": 404,
                "/healthz": 404,
                "/openapi.json": 404,
                "/proxy/v1/me": 403,
                "/webhooks/shopify": 401,
            },
        },
        "runtime": {key: expected for key, (expected, _) in BASELINE.items()},
        "secrets": secrets,
        "secret_scan": {
            "revision": REVISION,
            "tool": "gitleaks",
            "scope": "git_history",
            "findings": 0,
        },
        "offsite": {
            "bucket": {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled"}},
            "database": {"retention_class": "daily", "head": head(30)},
            "media": {"retention_class": "media", "head": head(730)},
        },
        "restore_drill": {
            "completed_at": ago(days=30),
            "rpo_seconds": 300,
            "rto_seconds": 28800,
            "checks": dict.fromkeys(
                ("database", "media", "services", "decrypted_fields", "smoke_tests"),
                True,
            ),
        },
    }


def by_name(rows):
    return {row["check"]: row for row in rows}


def test_f1_checks_coverage_and_evidence_boundaries():
    doc = evidence()
    good = evidence_checks(doc, "production", REVISION, NOW)
    assert len(good) == 7 and all(item["status"] == "pass" for item in good)
    assert all(
        item["status"] == "unverified"
        for item in evidence_checks(doc, "staging", REVISION, NOW)
    )
    assert all(
        item["status"] == "unverified"
        for item in evidence_checks(
            doc, "production", REVISION, NOW + timedelta(days=2)
        )
    )

    doc["network"]["listeners"][0]["rules"][1]["Conditions"][0]["PathPatternConfig"][
        "Values"
    ].append("/*")
    doc["network"]["public_probes"]["/admin/v1"] = 200
    doc["secrets"]["admin"]["injection"]["environment_names"].append(
        "ORFATE_ADMIN_MFA_KEY"
    )
    doc["secrets"]["worker"]["describe"]["DeletedDate"] = NOW.isoformat()
    doc["runtime"]["ai_timeout_seconds"] = "DO-NOT-PRINT@example.test"
    doc["secret_scan"]["findings"] = 1
    doc["offsite"]["database"]["head"]["ObjectLockMode"] = "GOVERNANCE"
    doc["restore_drill"]["checks"]["media"] = False
    failed = by_name(evidence_checks(doc, "production", REVISION, NOW))
    assert all(item["status"] == "fail" for item in failed.values())
    assert "DO-NOT-PRINT" not in json.dumps(failed)
    assert "arn:fixture" not in json.dumps(failed)
    assert timestamp("2026-11-24T12:00:00") is None


def test_f1_database_is_readonly_and_catalog_gate_surfaces_public_codes(database):
    def database_url(role):
        return psycopg.conninfo.make_conninfo(database, user=role)

    initial = by_name(run_database(database_url("role_readonly"), NOW))
    assert initial["security.database_roles"]["status"] == "pass", initial
    assert all(
        item["status"] == "unverified"
        for item in run_database(database_url("postgres"), NOW)
    )
    assert all(
        item["reason"] == "verified_tls_required"
        for item in run_database(
            database_url("role_readonly"), NOW, verify_replica=True
        )
    )

    code = "F1-" + uuid4().hex
    with psycopg.connect(database, user="postgres") as db:
        db.execute(
            "INSERT INTO products(product_code,attributeless,published) VALUES (%s,false,true)",
            (code,),
        )
        db.execute(
            "GRANT SELECT(production_cost_minor) ON product_batches TO role_storefront"
        )
    try:
        current = by_name(run_database(database_url("role_readonly"), NOW))
        assert current["security.database_roles"]["references"] == ["role_storefront"]
        assert current["catalog.composition"]["status"] == "fail"
        assert code in current["catalog.composition"]["references"]
        assert current["catalog.element_coverage"]["counts"].keys() == {
            "wood",
            "fire",
            "earth",
            "metal",
            "water",
        }
        assert "production_cost_minor" not in json.dumps(current)
        with psycopg.connect(database, user="role_readonly", autocommit=True) as report:
            report.execute("SELECT order_no,missing FROM preflight_order_retention")
            for query in (
                "SELECT checkout_email_enc FROM orders",
                "SELECT value FROM settings",
                "INSERT INTO settings(setting_key,value) VALUES ('preflight.invalid','{}')",
            ):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    report.execute(query)
    finally:
        with psycopg.connect(database, user="postgres") as db:
            db.execute("DELETE FROM products WHERE product_code=%s", (code,))
            db.execute(
                "REVOKE SELECT(production_cost_minor) ON product_batches FROM role_storefront"
            )


def test_wo29_preflight_detects_operations_guard_and_write_grant(database):
    from psycopg.rows import dict_row

    from tools.preflight.database import role_check

    def check():
        with psycopg.connect(
            database, user="role_readonly", row_factory=dict_row
        ) as db:
            return role_check(db)

    assert check()["status"] == "pass"
    with psycopg.connect(database, user="role_migrate", autocommit=True) as owner:
        owner.execute("ALTER TABLE operations DISABLE TRIGGER operations_append_only")
        try:
            result = check()
            assert result["status"] == "fail"
            assert result["missing_ledger_guards"] == 1
        finally:
            owner.execute(
                "ALTER TABLE operations ENABLE TRIGGER operations_append_only"
            )
        owner.execute("GRANT UPDATE ON operations TO role_admin")
        try:
            result = check()
            assert result["status"] == "fail"
            assert "role_admin" in result["references"]
        finally:
            owner.execute("REVOKE UPDATE ON operations FROM role_admin")
    assert check()["status"] == "pass"
