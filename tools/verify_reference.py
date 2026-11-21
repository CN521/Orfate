"""Run the two unmodified vendor acceptance programs."""

import os
import subprocess
import sys

from app.algorithms.reference import ENGINE_NAME, PRODUCT_NAME, VENDOR


def main() -> int:
    env = {**os.environ, "PYTHONUTF8": "1"}
    engine = subprocess.run(
        [sys.executable, "-B", "tests/run_tests.py"],
        cwd=VENDOR / ENGINE_NAME,
        env=env,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    sys.stdout.write(engine.stdout)
    sys.stderr.write(engine.stderr)
    reference_passed = engine.returncode == 0 and engine.stdout.rstrip().endswith(
        "用例 311，不一致 0"
    )
    product = subprocess.run(
        [sys.executable, "-B", "-m", "tests.run_tests"],
        cwd=VENDOR / PRODUCT_NAME,
        env=env,
        check=False,
    )
    return int(not reference_passed or product.returncode != 0)


if __name__ == "__main__":
    raise SystemExit(main())
