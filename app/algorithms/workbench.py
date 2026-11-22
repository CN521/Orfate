import hashlib
import json
from functools import cache

from app.algorithms.composition_adapter import (
    DIMENSIONS,
    _library,
    bill_of_materials,
    compute_product,
    library_snapshot,
)
from app.algorithms.reference import ENGINE_NAME, ENGINE_VERSION, VENDOR, composition


@cache
def population():
    name = f"population_v{ENGINE_VERSION}.json"
    path = f"{ENGINE_NAME}/{name}"
    manifest = dict(
        reversed(line.split("  ", 1))
        for line in (VENDOR / "CHECKSUMS.sha256")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    data = (VENDOR / path).read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest.get(path):
        raise ValueError("模拟客群文件完整性校验失败")
    payload = json.loads(data)
    if payload["engine_version"] != ENGINE_VERSION or payload["size"] != len(
        payload["people"]
    ):
        raise ValueError("模拟客群版本无效")
    return payload, {
        "name": name,
        "engine_version": ENGINE_VERSION,
        "reference_date": payload["reference_date"],
        "size": payload["size"],
    }


def calculate(snapshot, product):
    result = compute_product(snapshot, product)
    result["materials"] = bill_of_materials(snapshot, product)
    return result


def design_precheck(vector, untruncated):
    people, metadata = population()
    return composition().design_preview(vector, people, untruncated) | {
        "population": metadata
    }


def apply_preset(snapshot, preset, assignment):
    library, _ = _library(
        library_snapshot(snapshot.rows | {"presets": [preset]}, snapshot.version)
    )
    parts, _record = library.apply_preset(str(preset["id"]), assignment)
    reverse = {value: key for key, value in DIMENSIONS.items()}
    return [
        {
            **part,
            "dims": {
                reverse.get(key, key): value for key, value in part["dims"].items()
            },
        }
        for part in parts
    ]


def prefill(items, basis, fixed):
    return composition().share_prefill(items, basis, fixed)
