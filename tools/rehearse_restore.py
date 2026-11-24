"""Run the database and versioned-media recovery drill on disposable local resources."""

import argparse
import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

BACKUP_ENV = {
    "ORFATE_OFFSITE_BUCKET": "local-archive",
    "ORFATE_MEDIA_BUCKET": "local-media",
}
DEMO_DATA = {
    "v1": b"generated attachment version one",
    "v2": b"generated attachment version two",
    "removed": b"generated attachment removed later",
}
READING_INPUT = {
    "birth": {
        "year": 1989,
        "month": 7,
        "day": 8,
        "time_precision": "exact",
        "hour": 12,
        "minute": 5,
        "place_id": "us-new-york",
        "gender": "female",
    },
}
SIGN = """
import hmac
import json
import os
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

method, path, payload, code, sign_proxy = json.load(sys.stdin)
fields = dict(shop=os.environ["ORFATE_SHOPIFY_SHOP_DOMAIN"], logged_in_customer_id="",
              path_prefix="/apps/orfate", timestamp=str(int(time.time())))
if sign_proxy:
    fields["signature"] = hmac.digest(
        os.environ["ORFATE_SHOPIFY_APP_PROXY_SECRET"].encode(),
        "".join(f"{key}={value}" for key,value in sorted(fields.items())).encode(),
        "sha256",
    ).hex()
headers = {"Content-Type":"application/json", "Idempotency-Key":"local-restore-reading"}
if code:
    headers["X-Orfate-Guest-Code"] = code
request = Request("http://127.0.0.1:8000/proxy/v1" + path + "?" + urlencode(fields),
                  method=method, headers=headers,
                  data=json.dumps(payload).encode() if payload is not None else None)
try:
    with urlopen(request, timeout=20) as result:
        print(json.dumps([result.status,json.load(result)]))
except HTTPError as error:
    print(json.dumps([error.code,json.load(error)]))
"""


class LocalObjects:
    """In-memory S3 transport with separate source versions and archive objects."""

    def __init__(self):
        self.versions = []
        self.markers = []
        self.archives = {}

    def get_paginator(self, name):
        if name == "list_object_versions":
            return SimpleNamespace(
                paginate=lambda **_kwargs: [
                    {"Versions": self.versions, "DeleteMarkers": self.markers}
                ]
            )
        if name == "list_objects_v2":
            return SimpleNamespace(
                paginate=lambda **_kwargs: [
                    {
                        "Contents": [
                            {"Key": key, "LastModified": data["written"]}
                            for key, data in self.archives.items()
                        ]
                    }
                ]
            )
        raise ValueError(name)

    def get_object(self, *, Bucket, Key, VersionId):
        assert Bucket == BACKUP_ENV["ORFATE_MEDIA_BUCKET"]
        assert any(
            row["Key"] == Key and row["VersionId"] == VersionId for row in self.versions
        )
        return {"Body": io.BytesIO(DEMO_DATA[VersionId])}

    def get_object_lock_configuration(self, *, Bucket):
        return {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled"}}

    def upload_file(self, path, bucket, key, *, ExtraArgs):
        self.archives[key] = {
            "ciphertext": Path(path).read_bytes(),
            "written": datetime.now(UTC),
            "mode": ExtraArgs["ObjectLockMode"],
            "expires": ExtraArgs["ObjectLockRetainUntilDate"],
            "metadata": ExtraArgs["Metadata"],
        }

    def head_object(self, *, Bucket, Key):
        data = self.archives[Key]
        return {
            "ContentLength": len(data["ciphertext"]),
            "ObjectLockMode": data["mode"],
            "ObjectLockRetainUntilDate": data["expires"],
            "Metadata": data["metadata"],
        }

    def download_file(self, bucket, key, target):
        Path(target).write_bytes(self.archives[key]["ciphertext"])


def backup_process():
    import backup
    import psycopg
    import pull_backup

    def connection(which):
        return os.environ["ORFATE_RECOVERY_" + which]

    def run_backup():
        with psycopg.connect(connection("REPORT"), autocommit=True) as db:
            if backup.run(db) != 0:
                raise RuntimeError("Backup pipeline did not complete")
            records = dict(
                db.execute(
                    "SELECT setting_key,value FROM settings WHERE setting_key IN ('backup_status','media_backup_status')"
                ).fetchall()
            )
        assert all(item["status"] == "ok" for item in records.values())
        return records

    def source_record(key, version, timestamp):
        return {"Key": key, "VersionId": version, "LastModified": timestamp}

    def decrypt(ciphertext, key):
        return subprocess.run(
            ["age", "--decrypt", "--identity", str(key)],
            input=ciphertext,
            capture_output=True,
            check=True,
        ).stdout

    def verify_ciphertext(client, object_key):
        data = client.archives[object_key]
        payload = data["ciphertext"]
        assert hashlib.sha256(payload).hexdigest() == data["metadata"]["sha256"]
        return payload

    store = LocalObjects()
    with psycopg.connect(connection("OWNER")) as db:
        db.execute(
            "INSERT INTO public.media_files(object_path,type,visibility,checksum) "
            "VALUES ('photos/retained','photo','private',%s)",
            (hashlib.sha256(DEMO_DATA["v1"]).hexdigest(),),
        )
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        key = work / "ephemeral.agekey"
        subprocess.run(["age-keygen", "-o", str(key)], capture_output=True, check=True)
        recipient = subprocess.check_output(
            ["age-keygen", "-y", str(key)], text=True
        ).strip()
        os.environ.update(
            BACKUP_ENV,
            ORFATE_BACKUP_DATABASE_URI=connection("EXPORT"),
            ORFATE_BACKUP_AGE_RECIPIENT=recipient,
        )
        past = datetime.now(UTC) - timedelta(seconds=4)
        store.versions = [
            source_record("photos/retained", "v1", past),
            source_record("photos/removed", "removed", past),
        ]

        with (
            patch.object(backup, "destination", return_value=store),
            patch.object(backup.boto3, "client", return_value=store),
            patch.object(pull_backup, "destination", return_value=store),
        ):
            first = run_backup()
            cut = datetime.fromisoformat(
                first["media_backup_status"]["last_success_at"]
            )
            update = cut + timedelta(seconds=1)
            store.versions.append(source_record("photos/retained", "v2", update))
            store.markers.append(source_record("photos/removed", "tombstone", update))
            with psycopg.connect(connection("OWNER")) as db:
                db.execute(
                    "UPDATE public.media_files SET checksum=%s "
                    "WHERE object_path='photos/retained'",
                    (hashlib.sha256(DEMO_DATA["v2"]).hexdigest(),),
                )
            while datetime.now(UTC).replace(microsecond=0) < update:
                time.sleep(0.1)
            second = run_backup()
            assert (
                first["media_backup_status"]["objects"]
                == second["media_backup_status"]["objects"]
                == 2
            )

            # Distinguish the restored SQL snapshot from the subsequent state of the source.
            with psycopg.connect(connection("OWNER")) as db:
                db.execute(
                    "INSERT INTO public.settings(setting_key,value,modified_at) "
                    "VALUES ('recovery.post_backup','true',now())"
                )

            archive_key = second["backup_status"]["object_key"]
            artifact = store.archives[archive_key]
            original = verify_ciphertext(store, archive_key)
            artifact["ciphertext"] = b"corrupt fixture"
            try:
                pull_backup.pull(work / "download")
            except RuntimeError as error:
                assert "checksum" in str(error)
            else:
                raise RuntimeError("Corrupt download was accepted")
            artifact["ciphertext"] = original
            archive = pull_backup.pull(work / "download")
            assert backup.digest(archive) == second["backup_status"]["sha256"]

        started = time.monotonic()
        database = decrypt(archive.read_bytes(), key)
        subprocess.run(
            [
                "pg_restore",
                "--no-owner",
                "--exit-on-error",
                "--single-transaction",
                "--dbname",
                connection("RESTORE"),
            ],
            input=database,
            capture_output=True,
            check=True,
        )
        db_seconds = round(time.monotonic() - started, 3)
        with psycopg.connect(connection("RESTORE")) as db:
            assert db.execute(
                "SELECT version_num FROM public.alembic_version"
            ).fetchone() == ("0024",)
            assert db.execute(
                "SELECT count(*) FROM public.guest_readings"
            ).fetchone() == (1,)
            ((database_checksum,),) = db.execute(
                "SELECT checksum FROM public.media_files WHERE object_path='photos/retained'"
            ).fetchall()
            assert db.execute(
                "SELECT count(*) FROM public.settings WHERE setting_key='recovery.post_backup'"
            ).fetchone() == (0,)

        started = time.monotonic()
        history = {}
        live = {}
        for report in (first, second):
            manifest = verify_ciphertext(
                store, report["media_backup_status"]["object_key"]
            )
            for entry in sorted(
                json.loads(decrypt(manifest, key)), key=lambda row: row["last_modified"]
            ):
                if entry["delete_marker"]:
                    live.pop(entry["key"], None)
                else:
                    body = decrypt(verify_ciphertext(store, entry["object_key"]), key)
                    assert body == DEMO_DATA[entry["version"]]
                    live[entry["key"]] = body
                    history[(entry["key"], entry["version"])] = body
        assert live == {"photos/retained": DEMO_DATA["v2"]} and len(history) == 3
        assert hashlib.sha256(live["photos/retained"]).hexdigest() == database_checksum
        return {
            "database_restore_seconds": db_seconds,
            "media_replay_seconds": round(time.monotonic() - started, 3),
            "database_archive_sha256": backup.digest(archive),
            "guest_readings_restored": 1,
            "media_records_restored": 1,
            "media_versions_restored": len(history),
            "media_delete_markers_replayed": 1,
            "media_database_checksum_matched": True,
            "corrupted_download_rejected": True,
            "post_backup_write_absent": True,
        }


def rehearse(app, backup):
    from tools.rehearse_rollback import ROLES, ROOT, docker, wait_for

    endpoint = docker(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    ).stdout.strip()
    if os.environ.get("DOCKER_HOST") or urlsplit(endpoint).scheme not in {
        "npipe",
        "unix",
    }:
        raise RuntimeError("Use a local Docker engine")
    uid = "orfate-restore-" + uuid4().hex[:8]
    source, target = (f"{uid}-{part}" for part in ("source", "target"))
    containers = []
    services = json.loads(
        (ROOT / "infra/aws/services.json").read_text(encoding="utf-8")
    )["Resources"]

    def dsn(host, role):
        return f"host={host} dbname=orfate_recovery user={role}"

    def boot(name, image, extra, args=()):
        containers.append(name)
        docker(
            "run",
            "-d",
            "--name",
            name,
            "--pull=never",
            "--network",
            uid,
            *extra,
            image,
            *args,
        )

    def sql(host, source_text, role="postgres"):
        return docker(
            "exec",
            "-i",
            host,
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-d",
            "orfate_recovery",
            "-U",
            role,
            input_text=source_text,
        ).stdout.strip()

    def start_services(host, namespace, roles):
        cache = f"{uid}-{namespace}-redis"
        boot(cache, "redis:7-alpine", ())
        result = {}
        for role in roles:
            definition = services[role + "Task"]["Properties"]["ContainerDefinitions"][
                0
            ]
            env = {
                "ORFATE_CELERY_BROKER_URL": f"redis://{cache}:6379/0",
                "ORFATE_STOREFRONT_READINGS_ENABLED": "true",
                "ORFATE_LOCAL_READING_KEY": base64.b64encode(b"r" * 32).decode(),
                "ORFATE_SHOPIFY_SHOP_DOMAIN": "orfate-restore-test.myshopify.com",
                "ORFATE_SHOPIFY_APP_PROXY_SECRET": "synthetic-fixture-only",
            }
            if role != "Beat":
                env[f"ORFATE_{role.upper()}_DATABASE_URL"] = dsn(
                    host, f"role_{role.lower()}"
                )
            passed = [arg for k, v in env.items() for arg in ("-e", f"{k}={v}")]
            name = f"{uid}-{namespace}-{role.lower()}"
            boot(name, app, ("--no-healthcheck", *passed), definition["Command"])
            kind, *command = definition["HealthCheck"]["Command"]
            assert kind == "CMD"
            result[role] = (name, command)
        for role, (name, command) in result.items():
            wait_for(
                role,
                lambda name=name, command=command: (
                    docker("exec", name, *command, check=False).returncode == 0
                ),
            )
        return result["Storefront"][0]

    def proxy(name, method, path, body=None, code=None, *, signed=True):
        payload = json.dumps([method, path, body, code, signed])
        return json.loads(
            docker("exec", "-i", name, "python", "-c", SIGN, input_text=payload).stdout
        )

    def validate_source():
        origin = start_services(source, "origin", ("Storefront",))
        status, reading = proxy(origin, "POST", "/readings", READING_INPUT)
        if status != 200:
            raise RuntimeError(
                "Synthetic reading could not be created, HTTP " + str(status)
            )
        return reading

    try:
        docker("network", "create", "--internal", uid)
        for host in (source, target):
            boot(
                host,
                "postgres:16-alpine",
                (
                    "-e",
                    "POSTGRES_DB=orfate_recovery",
                    "-e",
                    "POSTGRES_HOST_AUTH_METHOD=trust",
                ),
            )
            wait_for(
                host,
                lambda host=host: (
                    docker(
                        "exec",
                        host,
                        "pg_isready",
                        "-h",
                        "127.0.0.1",
                        "-U",
                        "postgres",
                        check=False,
                    ).returncode
                    == 0
                ),
            )
            for script in ("bootstrap_db_roles.sql", "bootstrap_backup_roles.sql"):
                sql(host, (ROOT / "tools" / script).read_text(encoding="utf-8"))
        url = f"postgresql+psycopg://role_migrate@{source}:5432/orfate_recovery"
        docker(
            "run",
            "--rm",
            "--pull=never",
            "--network",
            uid,
            "-e",
            "ORFATE_DATABASE_URL=" + url,
            app,
            "python",
            "-m",
            "alembic",
            "upgrade",
            "head",
        )
        sql(
            source,
            (ROOT / "tools/grant_backup_access.sql").read_text(encoding="utf-8"),
            "role_migrate",
        )
        reading = validate_source()
        print("Synthetic encrypted reading created", file=sys.stderr, flush=True)
        backup_env = [
            arg
            for label, value in {
                "REPORT": dsn(source, "role_backup_report"),
                "EXPORT": dsn(source, "role_backup"),
                "OWNER": dsn(source, "postgres"),
                "RESTORE": dsn(target, "role_migrate"),
            }.items()
            for arg in ("-e", f"ORFATE_RECOVERY_{label}={value}")
        ]
        for path in (Path(__file__), ROOT / "infra/aws/pull_backup.py"):
            backup_env.extend(
                (
                    "--mount",
                    f"type=bind,source={path},target=/srv/orfate-backup/{path.name},readonly",
                )
            )
        started = time.monotonic()
        recovered = docker(
            "run",
            "--rm",
            "--pull=never",
            "--network",
            uid,
            *backup_env,
            backup,
            "python",
            "rehearse_restore.py",
            "--inside",
            check=False,
        )
        if recovered.returncode:
            raise RuntimeError(recovered.stderr.strip() or recovered.stdout.strip())
        report = json.loads(recovered.stdout)
        docker("stop", source, f"{uid}-origin-storefront", f"{uid}-origin-redis")
        app_started = time.monotonic()
        storefront = start_services(target, "restored", ROLES)
        assert proxy(storefront, "GET", "/ping") == [200, {"status": "ok"}]
        assert proxy(storefront, "GET", "/ping", signed=False)[0] == 403
        path = "/readings/" + reading["reading_id"]
        assert proxy(storefront, "GET", path)[0] == 404
        status, restored = proxy(storefront, "GET", path, code=reading["guest_code"])
        assert status == 200 and restored["reading"] == reading["reading"]
        assert proxy(storefront, "POST", "/readings", READING_INPUT) == [200, reading]
        assert sql(target, "SELECT count(*) FROM public.guest_readings") == "1"
        report.update(
            verified_at=datetime.now(ZoneInfo("Asia/Hong_Kong")).isoformat(
                timespec="seconds"
            ),
            application_image=app,
            backup_image=backup,
            restore_health_seconds=round(time.monotonic() - app_started, 3),
            backup_and_drill_seconds=round(time.monotonic() - started, 3),
            services=list(ROLES),
            signed_reading_restored=True,
            unsigned_proxy_http=403,
            signed_reading_without_code_http=404,
            idempotent_reading_retry=True,
            fresh_redis=True,
            object_transport="in-memory S3 fixture",
        )
        return report
    finally:
        if containers:
            docker("rm", "-f", "-v", *containers, check=False)
        docker("network", "rm", uid, check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application-image")
    parser.add_argument("--backup-image")
    parser.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.inside:
        print(json.dumps(backup_process()))
    else:
        if not args.application_image or not args.backup_image:
            parser.error("Both local image references are required")
        print(json.dumps(rehearse(args.application_image, args.backup_image), indent=2))


if __name__ == "__main__":
    main()
