"""Encrypted logical backup and versioned media export; volume 4 §14."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import boto3
import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

BACKUP_ERRORS = (
    BotoCoreError,
    ClientError,
    OSError,
    RuntimeError,
    ValueError,
    subprocess.SubprocessError,
)


def setting(key: str) -> str:
    value = os.environ.get(key)
    if not value:
        raise ValueError(f"Missing runtime setting: {key}")
    return value


def destination():
    endpoint = setting("ORFATE_OFFSITE_ENDPOINT")
    parsed = urlsplit(endpoint)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Offsite storage requires an HTTPS endpoint")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=setting("ORFATE_OFFSITE_REGION"),
        aws_access_key_id=setting("ORFATE_OFFSITE_ACCESS_KEY_ID"),
        aws_secret_access_key=setting("ORFATE_OFFSITE_SECRET_ACCESS_KEY"),
    )


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def upload(client, bucket, key, path, retain_until):
    checksum = digest(path)
    client.upload_file(
        str(path),
        bucket,
        key,
        ExtraArgs={
            "ObjectLockMode": "COMPLIANCE",
            "ObjectLockRetainUntilDate": retain_until,
            "ChecksumAlgorithm": "SHA256",
            "Metadata": {"sha256": checksum},
        },
    )
    head = client.head_object(Bucket=bucket, Key=key)
    if (
        head.get("ObjectLockMode") != "COMPLIANCE"
        or head.get("ObjectLockRetainUntilDate", datetime.min.replace(tzinfo=UTC))
        < retain_until
        or head.get("ContentLength") != path.stat().st_size
        or head.get("Metadata", {}).get("sha256") != checksum
    ):
        raise RuntimeError(
            "Destination did not confirm the expected retention and metadata"
        )
    return {"object_key": key, "sha256": checksum, "size_bytes": path.stat().st_size}


def save_dump(path: Path, recipient: str) -> None:
    fields = {
        "dbname": "PGDATABASE",
        "host": "PGHOST",
        "port": "PGPORT",
        "user": "PGUSER",
        "password": "PGPASSWORD",
        "sslmode": "PGSSLMODE",
        "sslrootcert": "PGSSLROOTCERT",
        "application_name": "PGAPPNAME",
    }
    dsn = conninfo_to_dict(setting("ORFATE_BACKUP_DATABASE_URI"))
    if dsn.keys() - fields.keys() or not {"host", "dbname", "user"} <= dsn.keys():
        raise ValueError("Invalid backup database connection settings")
    environment = {"PATH": os.environ["PATH"], "PGCONNECT_TIMEOUT": "5"}
    environment.update({fields[key]: val for key, val in dsn.items()})
    with subprocess.Popen(
        ["pg_dump", "--format=custom", "--no-owner"],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as dump:
        subprocess.run(
            ["age", "--recipient", recipient, "--output", str(path)],
            stdin=dump.stdout,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        dump.stdout.close()
        if dump.wait():
            raise RuntimeError("pg_dump failed")


def encrypt_media(body, path: Path, recipient: str) -> None:
    with subprocess.Popen(
        ["age", "--recipient", recipient, "--output", str(path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as cipher:
        with cipher.stdin:
            shutil.copyfileobj(body, cipher.stdin, length=1024 * 1024)
        if cipher.wait():
            raise RuntimeError("Attachment encryption failed")


def backup_media(client, bucket, recipient, work, cutoff, previous, suffix, aws_s3):
    source = setting("ORFATE_MEDIA_BUCKET")
    prefix = f"media/{cutoff.date()}/{suffix}"
    retained = cutoff + timedelta(days=730)
    manifest = []
    paginator = aws_s3.get_paginator("list_object_versions")
    for page in paginator.paginate(Bucket=source):
        for kind in ("Versions", "DeleteMarkers"):
            for item in page.get(kind, []):
                if item["LastModified"] > cutoff or (
                    previous is not None and item["LastModified"] < previous
                ):
                    continue
                key, version = item["Key"], item["VersionId"]
                record = {
                    "key": key,
                    "version": version,
                    "last_modified": item["LastModified"].isoformat(),
                    "delete_marker": kind == "DeleteMarkers",
                }
                if not record["delete_marker"]:
                    identifier = hashlib.sha256(
                        json.dumps([key, version], ensure_ascii=False).encode()
                    ).hexdigest()
                    path = work / "attachment.age"
                    body = aws_s3.get_object(Bucket=source, Key=key, VersionId=version)[
                        "Body"
                    ]
                    try:
                        encrypt_media(body, path, recipient)
                        record.update(
                            upload(
                                client,
                                bucket,
                                f"{prefix}/{identifier}.age",
                                path,
                                retained,
                            )
                        )
                    finally:
                        body.close()
                        path.unlink(missing_ok=True)
                manifest.append(record)
    document = work / "manifest.age"
    subprocess.run(
        ["age", "--recipient", recipient, "--output", str(document)],
        input=json.dumps(manifest, ensure_ascii=False).encode(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    return {
        "objects": len(manifest),
        **upload(client, bucket, f"{prefix}/manifest.age", document, retained),
    }


def record_status(connection, key, started_at, result=None):
    with connection.transaction():
        previous = connection.execute(
            "SELECT value FROM settings WHERE setting_key = %s FOR UPDATE", (key,)
        ).fetchone()
        old = previous[0] if previous else {}
        now = datetime.now(UTC)
        status = {
            **old,
            "last_attempt_at": started_at.isoformat(),
            "status": "ok" if result is not None else "failed",
        }
        if result is not None:
            status.update(last_success_at=started_at.isoformat(), **result)
        connection.execute(
            """
            INSERT INTO settings (setting_key, value, modified_at)
            VALUES (%s, %s, %s)
            ON CONFLICT (setting_key) DO UPDATE
            SET value = excluded.value, modified_at = excluded.modified_at,
                updated_at = excluded.modified_at, version = settings.version + 1
            """,
            (key, Jsonb(status), now),
        )
        if result is None:
            connection.execute(
                """
                INSERT INTO alerts (type, severity, content, status)
                VALUES (%s, 'important', 'Scheduled backup failed', 'open')
                """,
                (key,),
            )


def locked_bucket(client, bucket):
    response = client.get_object_lock_configuration(Bucket=bucket)
    if (
        response.get("ObjectLockConfiguration", {}).get("ObjectLockEnabled")
        != "Enabled"
    ):
        raise RuntimeError("Offsite object lock is required")


def run(connection) -> int | None:
    if not connection.execute(
        "SELECT pg_try_advisory_lock(hashtextextended('orfate:logical-backup', 0))"
    ).fetchone()[0]:
        return None
    started = datetime.now(UTC).replace(microsecond=0)
    suffix = started.strftime("%H%M%S")
    keys = ("backup_status", "media_backup_status")
    reports = dict.fromkeys(keys)
    try:
        client = destination()
        bucket = setting("ORFATE_OFFSITE_BUCKET")
        recipient = setting("ORFATE_BACKUP_AGE_RECIPIENT")
        locked_bucket(client, bucket)
        previous = connection.execute(
            "SELECT value->>'last_success_at' FROM settings WHERE setting_key = %s",
            ("media_backup_status",),
        ).fetchone()
        watermark = (
            datetime.fromisoformat(previous[0]) if previous and previous[0] else None
        )
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            try:
                path = work / "database.dump.age"
                save_dump(path, recipient)
                period, days = ("monthly", 365) if started.day == 1 else ("daily", 30)
                reports["backup_status"] = upload(
                    client,
                    bucket,
                    f"database/{period}/{started.date()}/{suffix}.dump.age",
                    path,
                    started + timedelta(days=days),
                )
            except BACKUP_ERRORS:
                print("database_backup_failed", flush=True)
            try:
                reports["media_backup_status"] = backup_media(
                    client,
                    bucket,
                    recipient,
                    work,
                    started,
                    watermark,
                    suffix,
                    boto3.client("s3"),
                )
            except BACKUP_ERRORS:
                print("media_backup_failed", flush=True)
    finally:
        for key, result in reports.items():
            record_status(connection, key, started, result)
    return int(any(result is None for result in reports.values()))


def main() -> int:
    try:
        with psycopg.connect(
            setting("ORFATE_BACKUP_REPORT_DSN"), autocommit=True, connect_timeout=5
        ) as connection:
            status = run(connection)
    except Exception:  # noqa: BLE001 - CloudWatch receives a fixed marker, never exception data.
        status = 1
    marker = {None: "backup_already_running", 0: "backup_success", 1: "backup_failed"}
    print(marker[status], flush=True)
    return status or 0


if __name__ == "__main__":
    raise SystemExit(main())
