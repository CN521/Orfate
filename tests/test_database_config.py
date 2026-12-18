import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("name", ["", "invalid-name", "invalid name"])
def test_invalid_database_name_is_rejected_before_collection(name):
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", __file__],
        cwd=Path(__file__).resolve().parents[1],
        env=os.environ | {"ORFATE_TEST_DATABASE": name},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "ORFATE_TEST_DATABASE must contain only" in result.stderr
