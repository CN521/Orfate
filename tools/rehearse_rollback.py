"""Rehearse the F4 rollback against disposable local Docker resources."""

import argparse
import base64
import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "intake" / "workspace" / "f4"
ROLES = ("Storefront", "Admin", "Intake", "Worker", "Beat")
DATABASE = "orfate_f4"
SHOP = "orfate-f4.myshopify.com"
PROXY_SECRET = "orfate-f4-synthetic-proxy"
SHOP_CODE = """
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

path, method, expected = sys.argv[1:]
params = dict(
    shop=os.environ["ORFATE_SHOPIFY_SHOP_DOMAIN"], logged_in_customer_id="",
    path_prefix="/apps/orfate", timestamp=str(int(time.time())),
)
signed = "".join(f"{key}={value}" for key, value in sorted(params.items()))
key = os.environ["ORFATE_SHOPIFY_APP_PROXY_SECRET"].encode()
params["signature"] = hmac.digest(key, signed.encode(), "sha256").hex()
url = "http://127.0.0.1:8000/proxy/v1" + path + "?" + urllib.parse.urlencode(params)
try:
    with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=5) as reply:
        value = json.load(reply)
    result = "token-issued" if value.get("token", "").startswith("v1.") else value.get("status")
except urllib.error.HTTPError as error:
    result = str(error.code) + ":" + json.load(error)["error"]["code"]
if result != expected:
    raise SystemExit(f"Unexpected synthetic signed probe result: {result}")
"""
START_PREVIEW = """
import { once } from "node:events";
import { writeFile } from "node:fs/promises";
import { startPreview } from "./tools/preview.mjs";
const server = startPreview(Number(process.argv[1]));
await once(server, "listening");
await writeFile(process.argv[2], String(server.address().port));
"""


def command(*args, input_text=None, check=True, timeout=75):
    return subprocess.run(
        args,
        cwd=ROOT,
        input=input_text,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=check,
        timeout=timeout,
    )


def docker(*args, **kwargs):
    return command("docker", *args, **kwargs)


def wait_for(label, predicate, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except (OSError, subprocess.CalledProcessError, ValueError):
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for {label}")


@contextmanager
def preview(source, enabled, port, output, label):
    env = {**os.environ, "ORFATE_PREVIEW_BAG_ENABLED": str(enabled).lower()}
    for name in ("ORFATE_PREVIEW_API_PORT", "ORFATE_PREVIEW_SIGNING_SECRET"):
        env.pop(name, None)
    port_file = output / f"{label}.port"
    with (output / f"{label}.log").open("wb") as log:
        proc = subprocess.Popen(
            (
                "node",
                "--input-type=module",
                "-e",
                START_PREVIEW,
                str(port),
                str(port_file),
            ),
            cwd=source,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            bound = wait_for(
                label,
                lambda: int(port_file.read_text()) if port_file.exists() else None,
            )
            yield bound
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def theme_probe(source, enabled, port):
    def fetch(path):
        with urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as reply:
            return reply.read()

    html = fetch("/products/stone-study")
    if (b" data-orfate-bag" in html) != enabled or b"Stone Study" not in html:
        raise RuntimeError("Theme rendered unexpected bag state")
    css = fetch("/assets/orfate.css")
    digest = hashlib.sha256(css).hexdigest()
    if (
        digest
        != hashlib.sha256((source / "theme/assets/orfate.css").read_bytes()).hexdigest()
    ):
        raise RuntimeError("Theme CSS does not match the selected source")
    return digest


class Rehearsal:
    def __init__(self, arguments, output):
        context = docker("context", "show").stdout.strip()
        endpoint = docker(
            "context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}"
        ).stdout.strip()
        if urlsplit(endpoint).scheme not in {"npipe", "unix"} or os.environ.get(
            "DOCKER_HOST"
        ):
            raise RuntimeError(
                "Use a local Docker socket or named pipe for the rehearsal"
            )
        self.names = set()
        self.network = "orfate-f4-" + uuid4().hex[:10]
        self.postgres = self.network + "-pg"
        self.redis = self.network + "-redis"
        self.output = output
        self.events = []
        self.previous = self.image_id(arguments.previous_image)
        self.candidate = self.image_id(arguments.candidate_image)
        if self.previous == self.candidate:
            raise RuntimeError("Previous and candidate images must be distinct")
        self.previous_theme = arguments.previous_theme
        self.candidate_theme = arguments.candidate_theme
        self.commands = json.loads(
            (ROOT / "infra/aws/services.json").read_text(encoding="utf-8")
        )["Resources"]
        self.env = {
            "ORFATE_ADMIN_ORIGIN": "http://127.0.0.1:8000",
            "ORFATE_CELERY_BROKER_URL": f"redis://{self.redis}:6379/0",
            "ORFATE_LOCAL_READING_KEY": base64.b64encode(b"f" * 32).decode(),
            "ORFATE_SHOPIFY_APP_PROXY_SECRET": PROXY_SECRET,
            "ORFATE_SHOPIFY_SHOP_DOMAIN": SHOP,
        }
        for role in ("storefront", "admin", "intake", "worker"):
            self.env[f"ORFATE_{role.upper()}_DATABASE_URL"] = self.db_url(
                "role_" + role
            )

    @staticmethod
    def image_id(image):
        return docker("image", "inspect", image, "--format", "{{.Id}}").stdout.strip()

    def db_url(self, role):
        return f"postgresql+psycopg://{role}@{self.postgres}:5432/{DATABASE}"

    def container(self, name, image, args, *, env=None):
        launch = [
            "run",
            "-d",
            "--pull=never",
            "--network",
            self.network,
            "--name",
            name,
            "--no-healthcheck",
        ]
        for key, value in (env or {}).items():
            launch.extend(("-e", f"{key}={value}"))
        self.names.add(name)
        docker(*launch, image, *args)

    def stop(self, *names):
        if not names:
            return
        docker("stop", "--time", "3", *names)
        docker("rm", "-v", *names)
        self.names.difference_update(names)

    def close(self):
        for role in ROLES:
            name = self.name(role)
            if name in self.names:
                log = docker("logs", "--tail", "40", name, check=False)
                (self.output / (role.lower() + ".log")).write_text(
                    log.stdout + log.stderr, encoding="utf-8"
                )
        if self.names:
            docker("rm", "-f", "-v", *sorted(self.names), check=False)
        docker("network", "rm", self.network, check=False)

    def psql(self, sql=None, *, role="postgres"):
        args = ("-c", sql) if sql is not None else ()
        return docker(
            "exec",
            "-i",
            self.postgres,
            "psql",
            "-X",
            "-U",
            role,
            "-d",
            DATABASE,
            "-qAt",
            "-v",
            "ON_ERROR_STOP=1",
            *args,
            input_text=None
            if sql is not None
            else (ROOT / "tools/bootstrap_db_roles.sql").read_text(encoding="utf-8"),
        ).stdout.strip()

    def migration(self, image, action, target, *, check=True):
        return docker(
            "run",
            "--rm",
            "--pull=never",
            "--network",
            self.network,
            "-e",
            "ORFATE_DATABASE_URL=" + self.db_url("role_migrate"),
            image,
            "python",
            "-m",
            "alembic",
            action,
            target,
            check=check,
        )

    def base(self):
        for image in (self.previous, self.candidate):
            docker(
                "run",
                "--rm",
                "--pull=never",
                "--network",
                "none",
                image,
                "python",
                "-c",
                "from app.algorithms.reference import verify_startup; verify_startup()",
            )
        docker("network", "create", "--internal", self.network)
        self.container(
            self.postgres,
            "postgres:16-alpine",
            (),
            env={"POSTGRES_HOST_AUTH_METHOD": "trust", "POSTGRES_DB": DATABASE},
        )
        self.container(self.redis, "redis:7-alpine", ())
        wait_for(
            "PostgreSQL",
            lambda: (
                docker(
                    "exec",
                    self.postgres,
                    "pg_isready",
                    "-h",
                    "127.0.0.1",
                    "-U",
                    "postgres",
                    "-d",
                    DATABASE,
                    check=False,
                ).returncode
                == 0
            ),
        )
        self.psql()
        self.migration(self.previous, "upgrade", "head")
        self.psql(
            "INSERT INTO public.settings(setting_key,value,modified_at) "
            "VALUES ('f4.synthetic_pre_release','{\"sample\":1}',now())"
        )
        docker(
            "exec",
            self.postgres,
            "pg_dump",
            "-U",
            "postgres",
            "-Fc",
            "-f",
            "/tmp/f4-before.dump",
            DATABASE,
        )
        docker(
            "cp",
            f"{self.postgres}:/tmp/f4-before.dump",
            str(self.output / "pre-release.dump"),
        )
        self.check_schema("0023", False, 1)
        print("Previous schema and local pre-release dump ready", flush=True)

    def check_schema(self, revision, view, expected_samples):
        current = self.psql(
            "SELECT version_num FROM public.alembic_version", role="role_migrate"
        )
        exists = (
            self.psql(
                "SELECT to_regclass('public.preflight_order_retention') IS NOT NULL"
            )
            == "t"
        )
        count = int(
            self.psql(
                "SELECT count(*) FROM public.settings WHERE setting_key LIKE 'f4.synthetic_%'"
            )
        )
        if (current, exists, count) != (revision, view, expected_samples):
            raise RuntimeError(
                f"Unexpected revision, reporting view, or synthetic row count: {current}, {exists}, {count}"
            )

    def name(self, role):
        return self.network + "-" + role.lower()

    def task(self, role):
        return self.commands[role + "Task"]["Properties"]["ContainerDefinitions"][0]

    def start(self, image, feature, roles=ROLES):
        for role in roles:
            self.container(
                self.name(role),
                image,
                self.task(role)["Command"],
                env={**self.env, "ORFATE_STOREFRONT_BAG_ENABLED": str(feature).lower()},
            )

    def stop_apps(self):
        self.stop(*(self.name(role) for role in ROLES if self.name(role) in self.names))

    def shop(self, path, method, expected):
        docker(
            "exec",
            self.name("Storefront"),
            "python",
            "-c",
            SHOP_CODE,
            path,
            method,
            expected,
        )

    def healthy(self, image, roles=ROLES):
        def probe(role):
            name = self.name(role)
            running = docker(
                "inspect", name, "--format", "{{.State.Running}} {{.Image}}"
            ).stdout.strip()
            if running != "true " + image:
                return False
            kind, *args = self.task(role)["HealthCheck"]["Command"]
            if kind != "CMD":
                raise RuntimeError(f"Expected an exec-form health check for {role}")
            return docker("exec", name, *args, check=False, timeout=12).returncode == 0

        def await_role(role):
            wait_for(role, lambda: probe(role))

        with ThreadPoolExecutor(max_workers=len(roles)) as pool:
            list(pool.map(await_role, roles))

    def event(self, label, since, **data):
        self.events.append(
            {"step": label, "seconds": round(time.monotonic() - since, 3), **data}
        )
        print(json.dumps(self.events[-1]), flush=True)

    def run(self):
        self.base()
        self.start(self.previous, True)
        self.healthy(self.previous)
        self.shop("/ping", "GET", "ok")
        self.shop("/cart/session", "POST", "token-issued")
        with preview(
            self.previous_theme, True, 0, self.output, "previous-before"
        ) as port:
            previous_css = theme_probe(self.previous_theme, True, port)
        self.stop_apps()

        self.migration(self.candidate, "upgrade", "head")
        self.psql(
            "INSERT INTO public.settings(setting_key,value,modified_at) "
            "VALUES ('f4.synthetic_candidate','{\"sample\":2}',now())"
        )
        self.check_schema("0024", True, 2)
        self.start(self.candidate, True)
        self.healthy(self.candidate)
        self.shop("/cart/session", "POST", "token-issued")
        with preview(self.candidate_theme, True, port, self.output, "candidate-before"):
            candidate_css = theme_probe(self.candidate_theme, True, port)
        if previous_css == candidate_css:
            raise RuntimeError("Expected different theme CSS for this F4 rehearsal")
        print(
            "Candidate image, signed bag request and candidate theme verified",
            flush=True,
        )

        rollback_started = time.monotonic()
        self.stop(self.name("Storefront"))
        self.start(self.candidate, False, ("Storefront",))
        self.healthy(self.candidate, ("Storefront",))
        self.shop("/cart/session", "POST", "503:service_paused")
        self.shop("/ping", "GET", "ok")
        with preview(
            self.candidate_theme, False, port, self.output, "candidate-disabled"
        ):
            if theme_probe(self.candidate_theme, False, port) != candidate_css:
                raise RuntimeError(
                    "Closing the flag unexpectedly changed the candidate theme"
                )
            self.event(
                "disable_bag",
                rollback_started,
                signed_bag_http=503,
                signed_ping_http=200,
            )

        step = time.monotonic()
        with preview(
            self.previous_theme, False, port, self.output, "previous-rolled-back"
        ):
            if theme_probe(self.previous_theme, False, port) != previous_css:
                raise RuntimeError("Previous theme checksum was not restored")
            self.event(
                "switch_theme",
                step,
                previous_css_sha256=previous_css,
                candidate_css_sha256=candidate_css,
            )
            step = time.monotonic()
            self.stop_apps()
            self.start(self.previous, False)
            self.healthy(self.previous)
            self.check_schema("0024", True, 2)
            self.shop("/cart/session", "POST", "503:service_paused")
            self.event(
                "restore_previous_image", step, services=list(ROLES), schema="0024"
            )

            step = time.monotonic()
            self.stop_apps()
            self.migration(self.candidate, "downgrade", "0023")
            self.check_schema("0023", False, 2)
            self.start(self.previous, False)
            self.healthy(self.previous)
            self.shop("/ping", "GET", "ok")
            self.shop("/cart/session", "POST", "503:service_paused")
            self.event(
                "downgrade_and_resume",
                step,
                schema="0023",
                synthetic_rows_preserved=2,
                signed_ping_http=200,
            )
            self.event("rollback_total", rollback_started)

            step = time.monotonic()
            denied = self.migration(self.previous, "downgrade", "0022", check=False)
            if (
                denied.returncode == 0
                or "requires a database snapshot" not in denied.stderr
            ):
                raise RuntimeError("Migration 0023 did not refuse to downgrade")
            self.check_schema("0023", False, 2)
            self.event("verify_snapshot_required_guard", step, schema="0023")

        return {
            "date": datetime.now(ZoneInfo("Asia/Hong_Kong")).isoformat(
                timespec="seconds"
            ),
            "environment": "local internal Docker network and loopback theme preview",
            "images": {"previous": self.previous, "candidate": self.candidate},
            "snapshot_sha256": hashlib.sha256(
                (self.output / "pre-release.dump").read_bytes()
            ).hexdigest(),
            "events": self.events,
        }


def project_theme(value):
    path = Path(value).resolve()
    if not path.is_relative_to(ROOT) or not (path / "tools/preview.mjs").is_file():
        raise argparse.ArgumentTypeError(
            "Supply a built storefront preview inside the project"
        )
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous-image", required=True)
    parser.add_argument("--candidate-image", required=True)
    parser.add_argument("--previous-theme", type=project_theme, required=True)
    parser.add_argument("--candidate-theme", type=project_theme, required=True)
    args = parser.parse_args()
    output = WORK / ("rehearsal-" + uuid4().hex[:8])
    output.mkdir(parents=True)
    print(f"Evidence folder: {output}", flush=True)
    rehearsal = Rehearsal(args, output)
    try:
        report = rehearsal.run()
        (output / "report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
    finally:
        rehearsal.close()


if __name__ == "__main__":
    main()
