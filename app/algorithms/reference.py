"""Load and verify the frozen reference packages (volume 2 §2.5, §3.4, §9)."""

import hashlib
import importlib
import os
import sys
import warnings
from functools import cache
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[2] / "vendor"
ENGINE_VERSION = "1.3.0"
PRODUCT_VERSION = "1.1.2"
ENGINE_NAME = f"Orfate_五行需求引擎_参考代码_v{ENGINE_VERSION}"
PRODUCT_NAME = f"Orfate_产品构成_参考代码_v{PRODUCT_VERSION}"
COLOR_PARAMS = ("color_params_v1.json", "cam16_regions_v3.json", "kfit_v1.json")


def require_unoptimized() -> None:
    if sys.flags.optimize or os.environ.get("PYTHONOPTIMIZE", "").strip():
        raise RuntimeError(
            "The reference engine requires Python assertions to remain enabled"
        )


def verify_color_parameters() -> None:
    manifest = {}
    for line in (VENDOR / "CHECKSUMS.sha256").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        manifest[name] = digest
    for filename in COLOR_PARAMS:
        name = f"{PRODUCT_NAME}/params/{filename}"
        actual = hashlib.sha256((VENDOR / name).read_bytes()).hexdigest()
        if actual != manifest.get(name):
            raise RuntimeError(
                f"Colour reference parameter integrity check failed: {filename}"
            )


def _load(name: str, directory: Path, expected: Path):
    if not expected.is_file():
        raise RuntimeError(f"Reference entry point is missing: {name}")
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    previous = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        # The reference ColorModel sets warning filters on import.
        with warnings.catch_warnings():
            module = importlib.import_module(name)
    finally:
        sys.dont_write_bytecode = previous
    if Path(module.__file__).resolve() != expected.resolve():
        raise RuntimeError(f"Unexpected reference module origin: {name}")
    return module


@cache
def engine():
    require_unoptimized()
    directory = Path(
        os.environ.get("ORFATE_ENGINE_DIR") or (VENDOR / ENGINE_NAME)
    ).resolve()
    module = _load("api", directory, directory / "api.py")
    if module.VERSION != ENGINE_VERSION:
        raise RuntimeError("Unexpected demand engine version")
    return module


@cache
def composition():
    require_unoptimized()
    verify_color_parameters()
    engine()
    directory = VENDOR / PRODUCT_NAME
    module = _load(
        "orfate_composition", directory, directory / "orfate_composition/__init__.py"
    )
    if module.__version__ != PRODUCT_VERSION:
        raise RuntimeError("Unexpected product composition version")
    return module


def verify_startup() -> None:
    require_unoptimized()
    engine()
    verify_color_parameters()
