"""Verify the complete contents of the two protected reference packages."""

import hashlib
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[1] / "vendor"
MANIFEST = VENDOR / "CHECKSUMS.sha256"


def main() -> int:
    expected = {}
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        expected[name] = digest

    actual = {
        path.relative_to(VENDOR).as_posix(): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in VENDOR.rglob("*")
        if path.is_file() and path != MANIFEST
    }
    missing = expected.keys() - actual.keys()
    extra = actual.keys() - expected.keys()
    changed = [
        name
        for name in expected.keys() & actual.keys()
        if expected[name] != actual[name]
    ]
    for label, paths in (
        ("missing", missing),
        ("untracked", extra),
        ("changed", changed),
    ):
        for name in sorted(paths):
            print(f"{label}: {name}")
    if missing or extra or changed:
        return 1
    print(f"Verified {len(actual)} reference files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
