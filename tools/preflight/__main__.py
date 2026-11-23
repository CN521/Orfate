"""Check a release using a reporting replica, the candidate theme and read-only evidence."""

import argparse
import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from tools.preflight.database import DB_CHECKS, run_database
from tools.preflight.evidence import evidence_checks, evidence_problem, mapping
from tools.preflight.report import result

ROOT = Path(__file__).resolve().parents[2]
THEME = ROOT / "frontend" / "storefront"
LOCAL_CSS = THEME / "theme" / "assets" / "orfate.css"
DATABASE_ENV = "ORFATE_PREFLIGHT_DATABASE_URL"


def revision(environment):
    try:
        if environment != "local":
            status = subprocess.run(
                [
                    "git",
                    "--no-optional-locks",
                    "status",
                    "--porcelain",
                    "--untracked-files=normal",
                ],
                cwd=ROOT,
                capture_output=True,
                timeout=10,
                check=True,
            )
            if status.stdout.strip():
                return None
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def read_evidence(path):
    if path is None:
        return {}
    try:
        if path.stat().st_size <= 2_000_000:
            return mapping(json.loads(path.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError):
        pass
    return {}


def design(path, browser, document, bound):
    if path is None:
        return result(
            "design.variables", "unverified", reason="candidate_theme_required"
        )
    try:
        if path.stat().st_size > 4_000_000:
            raise ValueError
        digest = document.get("theme_sha256")
        if bound and (
            not isinstance(digest, str)
            or hashlib.sha256(path.read_bytes()).hexdigest() != digest.casefold()
        ):
            return result(
                "design.variables",
                "unverified",
                reason="candidate_theme_digest_mismatch",
            )
        check = subprocess.run(
            [
                "node",
                str(THEME / "tools" / "design-audit.mjs"),
                str(path.resolve()),
                browser,
            ],
            cwd=THEME,
            capture_output=True,
            text=True,
            timeout=50,
            check=False,
        )
        details = mapping(json.loads(check.stdout))
        if details.get("check") == "design.variables" and details.get("status") in (
            "pass",
            "fail",
            "unverified",
        ):
            return details
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    return result(
        "design.variables", "unverified", reason="theme_or_browser_unavailable"
    )


def database(url, now, *, production):
    reason = "reporting_database_required"
    if url:
        try:
            return run_database(url, now, verify_replica=production)
        except (psycopg.Error, ValueError):
            reason = "reporting_database_unavailable_or_migration_missing"
    return [result(check, "unverified", reason=reason) for check in DB_CHECKS]


def run(options):
    now = datetime.now(UTC)
    rev = revision(options.environment)
    doc = read_evidence(options.evidence)
    local = options.environment == "local"
    checks = database(
        os.environ.get(DATABASE_ENV),
        now,
        production=options.environment == "production",
    )
    checks += evidence_checks(doc, options.environment, rev, now)
    theme = options.theme_css or (LOCAL_CSS if local else None)
    problem = None if local else evidence_problem(doc, options.environment, rev, now)
    checks.append(
        result("design.variables", "unverified", reason=problem)
        if problem
        else design(theme, options.browser, doc, not local)
    )
    total = {
        state: sum(check["status"] == state for check in checks)
        for state in ("pass", "fail", "unverified")
    }
    return {
        "environment": options.environment,
        "revision": rev,
        "summary": total,
        "checks": checks,
    }, 1 if total["fail"] else 2 if total["unverified"] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--environment", choices=("local", "staging", "production"), default="local"
    )
    parser.add_argument(
        "--evidence",
        type=Path,
        help="Sanitized read-only evidence captured for the target and commit",
    )
    parser.add_argument(
        "--theme-css", type=Path, help="Actual candidate theme's effective stylesheet"
    )
    parser.add_argument(
        "--browser", default="chrome", choices=("chrome", "msedge", "chromium")
    )
    options = parser.parse_args()
    if options.browser == "chromium":
        options.browser = ""
    report, status = run(options)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
