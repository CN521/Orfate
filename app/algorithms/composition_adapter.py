"""Database-to-Library adapter. The vendor owns the calculation and element mapping."""

import hashlib
import json
import re
from collections import OrderedDict
from dataclasses import dataclass
from functools import cache

from sqlalchemy import Engine, text

from app.algorithms.engine_adapter import ELEMENTS, _number
from app.algorithms.reference import PRODUCT_VERSION, composition, engine

DIMENSIONS = {
    "color": "颜色",
    "material": "材质",
    "origin": "来源",
    "craft": "工艺",
    "shape": "造型",
}
BASIC_COLORS = ("red", "yellow", "green", "blue", "white", "black")
INFO_FIELDS = {
    "基础构成": "base_composition",
    "明细": "details",
    "基础主导行": "base_dominant_element",
    "最低所需占比": "minimum_direction_share",
    "方向校验": "direction_validation",
    "提示": "notice",
}
REFERENCE_TYPES = {"色号": "swatch", "标签": "tag"}

QUERIES = {
    "swatches": """
        SELECT id, version, swatch_no, composition, input_levels
        FROM swatches WHERE deleted_at IS NULL ORDER BY id
    """,
    "tags": """
        SELECT t.id, t.version, v.id AS revision_id, v.version AS revision_version, v.revision,
               t.dimension, v.rationale, v.wood, v.fire, v.earth, v.metal, v.water
        FROM tags t JOIN tag_versions v ON v.id = t.current_version_id AND v.tag_id = t.id
        WHERE t.deleted_at IS NULL ORDER BY t.id
    """,
    "components": """
        SELECT id, version, component_no, name, dimension_refs, disabled
        FROM components WHERE deleted_at IS NULL ORDER BY id
    """,
    "presets": """
        SELECT p.id, p.version, v.id AS revision_id, v.version AS revision_version, v.revision, v.slots
        FROM presets p JOIN preset_versions v ON v.id = p.current_version_id AND v.preset_id = p.id
        WHERE p.deleted_at IS NULL ORDER BY p.id
    """,
    "materials": """
        SELECT m.id, m.version, c.component_no
        FROM materials m JOIN components c ON c.id = m.component_id
        WHERE m.deleted_at IS NULL AND c.deleted_at IS NULL ORDER BY m.id
    """,
}


@dataclass(frozen=True)
class LibrarySnapshot:
    version: str
    rows: dict[str, list[dict]]


def read_library(database: Engine) -> LibrarySnapshot:
    """Read a repeatable snapshot so its cache key and content describe one DB state."""
    with (
        database.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection,
        connection.begin(),
    ):
        connection.execute(text("SET TRANSACTION READ ONLY"))
        rows = library_rows(connection)
    database_id = (database.url.host, database.url.port, database.url.database)
    return library_snapshot(rows, database_id)


def library_snapshot(rows, database_id):
    revisions = {
        name: [
            (
                row["id"],
                row["version"],
                row.get("revision_id"),
                row.get("revision_version"),
            )
            for row in group
        ]
        for name, group in rows.items()
    }
    version = hashlib.sha256(json.dumps((database_id, revisions)).encode()).hexdigest()
    return LibrarySnapshot(version, rows)


def product_library(
    snapshot: LibrarySnapshot, component_numbers, material_numbers=()
) -> LibrarySnapshot:
    """Keep only the dependencies of the selected components."""
    components = [
        row
        for row in snapshot.rows["components"]
        if row["component_no"] in component_numbers
    ]
    dependencies = {"swatches": set(), "tags": set()}
    for row in components:
        for dimension, entries in row["dimension_refs"].items():
            kind = "swatches" if _dimension(dimension) == "颜色" else "tags"
            dependencies[kind].update(str(ref) for ref, _ in entries)
    rows = snapshot.rows | {
        "components": components,
        "swatches": [
            row
            for row in snapshot.rows["swatches"]
            if row["swatch_no"] in dependencies["swatches"]
        ],
        "tags": [
            row
            for row in snapshot.rows["tags"]
            if str(row["id"]) in dependencies["tags"]
        ],
        "presets": [],
        "materials": [
            row
            for row in snapshot.rows["materials"]
            if row["component_no"] in component_numbers or row["id"] in material_numbers
        ],
    }
    return library_snapshot(rows, snapshot.version)


def library_rows(connection):
    return {
        name: [dict(row) for row in connection.execute(text(query)).mappings()]
        for name, query in QUERIES.items()
    }


def _dimension(value: str) -> str:
    if value in DIMENSIONS:
        return DIMENSIONS[value]
    if value in DIMENSIONS.values() or re.fullmatch(r"[a-z][a-z0-9_]*", value):
        return value
    raise ValueError("Invalid composition dimension")


def _cn_vector(values):
    api = engine()
    if not all(_number(value) and 0 <= value <= 100 for value in values.values()):
        raise ValueError("Invalid composition fraction")
    if set(values) == set(api.EL):
        return {key: float(values[key]) for key in api.EL}
    if set(values) != set(api.EL_CN):
        raise ValueError("A complete five-element composition is required")
    return api._vec_cn(values)


def _colors():
    return dict(zip(BASIC_COLORS, composition().BASIC_COLORS, strict=True))


def _layers(values):
    lookup = _colors()
    return [lookup.get(value, value) for value in values]


def _elements(values):
    api = engine()
    return [api.EL_CN.get(value, value) for value in values]


def _dims(values):
    return {_dimension(key): value for key, value in values.items()}


_LIBRARY_CACHE = OrderedDict()


def _library(snapshot: LibrarySnapshot):
    if snapshot.version in _LIBRARY_CACHE:
        _LIBRARY_CACHE.move_to_end(snapshot.version)
        return _LIBRARY_CACHE[snapshot.version]
    reference = composition()
    lib = reference.Library()
    rows = snapshot.rows
    for row in rows["swatches"]:
        layers = _layers(row["input_levels"] or [])
        filled = [reference.COLOR_TO_ELEMENT[color] for color in layers]
        lib.add_color(row["swatch_no"], _cn_vector(row["composition"]), filled)
    for row in rows["tags"]:
        tag = str(row["id"])
        lib.set_tag(
            tag,
            _dimension(row["dimension"]),
            _cn_vector({key: row[key] for key in ELEMENTS}),
            row["rationale"] or "",
        )
        lib.tag[tag]["ver"] = row["revision"]
    for row in rows["components"]:
        dims = {
            dimension: [(str(ref), float(ratio)) for ref, ratio in entries]
            for dimension, entries in _dims(row["dimension_refs"]).items()
        }
        lib.set_component(row["component_no"], row["name"], dims)
    for row in rows["presets"]:
        preset = str(row["id"])
        lib.set_preset(
            preset, [{**slot, "dims": _dims(slot["dims"])} for slot in row["slots"]]
        )
        lib.preset[preset]["ver"] = row["revision"]
    material_map = {str(row["id"]): row["component_no"] for row in rows["materials"]}
    _LIBRARY_CACHE[snapshot.version] = (lib, material_map)
    if len(_LIBRARY_CACHE) > 4:
        _LIBRARY_CACHE.popitem(last=False)
    return lib, material_map


def _product(values):
    result = dict(values)
    parts = []
    for row in values["parts"]:
        part = {**row, "dims": _dims(row["dims"])}
        if row.get("color_keep") is not None:
            part["color_keep"] = _elements(row["color_keep"])
        if row.get("material") is not None:
            part["material"] = str(row["material"])
        parts.append(part)
    result["parts"] = parts
    if values.get("keep") is not None:
        result["keep"] = _elements(values["keep"])
    if values.get("direction") is not None:
        element, weight = values["direction"]
        result["direction"] = (_elements([element])[0], weight)
    return result


def compute_product(snapshot: LibrarySnapshot, product: dict) -> dict:
    reference = composition()
    lib, _ = _library(snapshot)
    result = reference.compute_product(lib, _product(product))
    info = {INFO_FIELDS[key]: value for key, value in result["info"].items()}
    info["base_composition"] = reference.to_en(info["base_composition"])
    info["base_dominant_element"] = engine().EL[info["base_dominant_element"]]
    details = []
    for detail in info["details"]:
        entry = {"component": detail["部件"]}
        if "颜色保留" in detail:
            entry["color_keep"] = [engine().EL[value] for value in detail["颜色保留"]]
        if "部件构成" in detail:
            entry["composition"] = reference.to_en(detail["部件构成"])
        details.append(entry)
    info["details"] = details
    record = result["record"]
    return {
        **{
            key: reference.to_en(result[key])
            for key in ("composition", "full", "untruncated")
        },
        "info": info,
        "record": {
            "references": [
                {"kind": REFERENCE_TYPES[kind], "ref": identifier, "revision": revision}
                for kind, identifier, revision in record["引用版本"]
            ],
            "preset": record["预设"],
            "untruncated_composition": reference.to_en(record["截断前构成"]),
            **({"share_basis": record["占比依据"]} if "占比依据" in record else {}),
        },
        "library_version": snapshot.version,
        "code_version": PRODUCT_VERSION,
    }


def stale_refs(snapshot: LibrarySnapshot, references: list[dict]) -> list[dict]:
    lib, _ = _library(snapshot)
    kinds = {english: native for native, english in REFERENCE_TYPES.items()}
    native = {
        "引用版本": [
            (kinds[row["kind"]], row["ref"], row["revision"]) for row in references
        ]
    }
    return [
        {
            "kind": REFERENCE_TYPES[row["类型"]],
            "ref": row["引用"],
            "used_revision": row["产品所用版本"],
            "current_revision": row["当前版本"],
        }
        for row in composition().stale_refs(lib, native)
    ]


def check_materials(snapshot: LibrarySnapshot, product: dict):
    _, materials = _library(snapshot)
    return composition().check_materials(_product(product), materials)


def bill_of_materials(snapshot: LibrarySnapshot, product: dict):
    _, materials = _library(snapshot)
    return composition().bill_of_materials(_product(product), materials)


@cache
def color_model():
    return composition().ColorModel()


def _samples(samples):
    if not samples or any(
        not isinstance(sample, (list, tuple))
        or len(sample) != 3
        or not all(_number(value) for value in sample)
        for sample in samples
    ):
        raise ValueError("Expected finite XYZ triples")
    return [tuple(map(float, sample)) for sample in samples]


def calculate_color(samples, layers) -> dict:
    reference = composition()
    result = color_model().composition(_samples(samples), _layers(layers))
    native_colors = {value: key for key, value in _colors().items()}
    return {
        "composition": reference.to_en(result["composition"]),
        "raw": reference.to_en(result["raw"]),
        "six": {native_colors[key]: value for key, value in result["six"].items()},
        "layers": [
            {"color": native_colors[row["层"]], "strength": row["强度"], "r": row["r"]}
            for row in result["layers"]
        ],
        "filled": [engine().EL[value] for value in result["filled"]],
        "flags": result["flags"],
        "samples": result["samples"],
        "code_version": PRODUCT_VERSION,
    }


def spot_check(swatch_samples, check_samples, threshold=None) -> dict:
    return composition().spot_check(
        color_model(), _samples(swatch_samples), _samples(check_samples), threshold
    )


def component_composition(snapshot: LibrarySnapshot, component_no: str) -> dict:
    library, _ = _library(snapshot)
    result = {}
    for key in library.component[component_no]["dims"]:
        vector, _ = library.dimension_composition(component_no, key)
        result[key] = composition().to_en(vector)
    return result


def component_compositions(
    snapshot: LibrarySnapshot, component_numbers: list[str]
) -> dict:
    return {
        number: component_composition(snapshot, number) for number in component_numbers
    }
