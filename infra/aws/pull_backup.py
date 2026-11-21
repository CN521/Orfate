"""Pull the latest encrypted database archive to the locally managed backup store."""

import argparse
import os
import re
import tempfile
from pathlib import Path

from backup import destination, digest, setting

ARCHIVE_KEY = re.compile(
    r"database/(daily|monthly)/(\d{4}-\d{2}-\d{2})/(\d{6})\.dump\.age"
)


def pull(output_directory: Path) -> Path:
    client = destination()
    bucket = setting("ORFATE_OFFSITE_BUCKET")
    pages = client.get_paginator("list_objects_v2").paginate(
        Bucket=bucket, Prefix="database/"
    )
    latest = max(
        (
            item
            for page in pages
            for item in page.get("Contents", [])
            if ARCHIVE_KEY.fullmatch(item["Key"])
        ),
        key=lambda item: item["LastModified"],
        default=None,
    )
    if latest is None:
        raise RuntimeError("No database backup is available")
    key = latest["Key"]
    period, day, time = ARCHIVE_KEY.fullmatch(key).groups()
    target_dir = output_directory / period
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{day}-{time}.dump.age"
    head = client.head_object(Bucket=bucket, Key=key)
    checksum = head.get("Metadata", {}).get("sha256", "")
    if head.get("ObjectLockMode") != "COMPLIANCE" or not re.fullmatch(
        "[0-9a-f]{64}", checksum
    ):
        raise RuntimeError(
            "Backup retention or checksum metadata could not be verified"
        )
    if target.is_file() and digest(target) == checksum:
        return target
    descriptor, name = tempfile.mkstemp(prefix=".orfate-download-", dir=target_dir)
    os.close(descriptor)
    partial = Path(name)
    try:
        client.download_file(bucket, key, str(partial))
        if digest(partial) != checksum:
            raise RuntimeError("Downloaded backup checksum did not match")
        partial.replace(target)
        return target
    finally:
        partial.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    print(pull(args.output_directory))


if __name__ == "__main__":
    main()
