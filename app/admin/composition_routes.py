import hashlib
import json
from collections import Counter
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError
from sqlalchemy import text

from app.admin import workspace
from app.admin.library_routes import normalize_dimension
from app.admin.procurement_routes import access, verify_operator
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin.runtime import database_engine
from app.algorithms.composition_adapter import (
    library_rows,
    library_snapshot,
    product_library,
)
from app.algorithms.engine_adapter import ELEMENTS, EngineInputError
from app.algorithms.workbench import apply_preset, calculate, design_precheck, prefill
from app.core.errors import ApiError
from app.core.service import Actor

router = APIRouter(prefix="/admin/v1/composition")
Element = Literal["wood", "fire", "earth", "metal", "water"]
Percentage = Annotated[FiniteFloat, Field(ge=0, le=100)]
Measure = Annotated[FiniteFloat, Field(gt=0, le=100_000)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot: str = Field(min_length=1, max_length=80)
    component: str = Field(min_length=1, max_length=120)
    share: Percentage
    include: bool = True
    dims: dict[str, Annotated[FiniteFloat, Field(ge=0, le=100_000)]] = Field(
        max_length=15
    )
    color_keep: list[Element] | None = Field(default=None, min_length=1, max_length=5)
    material: int | None = Field(default=None, gt=0)
    quantity: (
        Annotated[int, Field(strict=True, ge=-(10**9), le=10**9)]
        | Annotated[FiniteFloat, Field(ge=-(10**9), le=10**9)]
        | None
    ) = None
    shape: Literal["round", "flat"] | None = None
    diameter_mm: Measure | None = None
    length_mm: Measure | None = None
    width_mm: Measure | None = None


class PresetSource(BaseModel):
    id: int = Field(gt=0)
    revision: int = Field(gt=0)
    revision_id: int = Field(gt=0)


class Design(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parts: list[Part] = Field(min_length=1, max_length=50)
    keep: list[Element] | None = Field(default=None, min_length=1, max_length=5)
    direction: tuple[Element, Percentage] | None = None
    share_basis: Literal["area", "count", "manual"] = "manual"
    preset: PresetSource | None = None


class Preview(Design):
    version: int = Field(gt=0)


class Save(ConfirmedAction):
    design: Design
    version: int = Field(gt=0)
    preview_digest: Digest


class PrefillInput(BaseModel):
    parts: list[Part] = Field(min_length=1, max_length=50)
    basis: Literal["area", "count"]
    fixed: dict[str, Percentage] = Field(default_factory=dict, max_length=50)


class Assignment(BaseModel):
    preset_version: int = Field(gt=0)
    components: dict[str, str] = Field(max_length=40)


class BatchSelection(BaseModel):
    product_ids: list[int] = Field(min_length=1, max_length=20)


class BatchSave(ConfirmedAction, BatchSelection):
    preview_digest: Digest


PRODUCT = """
    SELECT p.id,p.version,p.product_code,p.attributeless,p.published,p.composition_id,
           pc.structure,pc.references_version,pc.code_version,pc.computed_at,pc.untruncated,
           CASE WHEN pc.id IS NULL THEN NULL ELSE
             jsonb_build_object('wood',pc.wood,'fire',pc.fire,'earth',pc.earth,'metal',pc.metal,'water',pc.water)
           END AS composition,
           m.payload->>'title' AS shopify_title
    FROM products p LEFT JOIN product_compositions pc ON p.composition_id=pc.id AND pc.product_id=p.id
    LEFT JOIN shopify_mirror_products m ON p.shopify_product_id=m.shopify_id
    WHERE p.deleted_at IS NULL AND COALESCE(m.payload->>'deleted','false')<>'true'
"""


def row_for(connection, product_id, *, lock=False):
    row = (
        connection.execute(
            text(PRODUCT + " AND p.id=:id" + (" FOR UPDATE OF p" if lock else "")),
            {"id": product_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise ApiError("not_found")
    return dict(row)


def snapshot(connection):
    return library_snapshot(library_rows(connection), "composition-workbench")


def run(request, function, *args, **kwargs):
    try:
        return request.app.state.algorithm_pool.run(function, *args, **kwargs)
    except EngineInputError as error:
        raise ApiError(error.code) from error
    except (ValueError, KeyError, AssertionError) as error:
        message = (
            str(error)
            if isinstance(error, ValueError)
            else "找不到配件或库引用，请核对设计。"
        )
        raise ApiError("validation_failed", {"message": message[:300]}) from error


def canonical_design(design):
    result = design.model_dump(mode="json", exclude_none=True)
    slots = set()
    for part in result["parts"]:
        name = part["slot"].strip()
        keys = [normalize_dimension(key) for key in part["dims"]]
        if not name or name in slots or len(set(keys)) != len(keys):
            raise ApiError("validation_failed", {"message": "部件位或维度重复。"})
        if part["include"] and part["share"] > 0 and not any(part["dims"].values()):
            raise ApiError(
                "validation_failed", {"message": f"{name} 没有计入任何维度。"}
            )
        slots.add(name)
        part["slot"] = name
        if "color_keep" in part:
            part["color_keep"] = list(dict.fromkeys(part["color_keep"]))
    if not any(part["include"] and part["share"] > 0 for part in result["parts"]):
        raise ApiError("validation_failed", {"message": "至少需要一个计入构成的部件。"})
    if "keep" in result:
        result["keep"] = list(dict.fromkeys(result["keep"]))
    return result


def check_preset_source(connection, design):
    if source := design.get("preset"):
        revision = connection.scalar(
            text("""
            SELECT revision FROM preset_versions WHERE id=:revision_id AND preset_id=:id
        """),
            source,
        )
        if revision != source["revision"]:
            raise ApiError("validation_failed", {"message": "预设版本不存在。"})


def prepare(connection, product, design, lib, request):
    if product["attributeless"]:
        raise ApiError("operation_conflict", {"message": "该作品已标记为无属性。"})
    check_preset_source(connection, design)
    numbers = Counter(part["component"] for part in design["parts"])
    legacy = Counter(
        part["component"] for part in (product["structure"] or {}).get("parts", [])
    )
    subset = product_library(
        lib,
        numbers,
        {part["material"] for part in design["parts"] if part.get("material")},
    )
    available = {row["component_no"]: row for row in subset.rows["components"]}
    for number, count in numbers.items():
        if number not in available or (
            available[number]["disabled"] and count > legacy[number]
        ):
            raise ApiError(
                "validation_failed", {"message": f"配件 {number} 不可新增或已移除。"}
            )
    payload = dict(design)
    if src := design.get("preset"):
        payload["preset_record"] = {"预设": str(src["id"]), "预设版本": src["revision"]}
    result = run(request, calculate, subset, payload)
    result["record"]["components"] = {
        code: row["version"] for code, row in available.items()
    }
    return result


def approval_digest(items):
    fields = [
        [
            product["id"],
            product["version"],
            design,
            result["library_version"],
            result["code_version"],
            result["composition"],
            result["untruncated"],
        ]
        for product, design, result in items
    ]
    return hashlib.sha256(
        json.dumps(fields, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


@router.get("/products")
def products(auth: Auth, user: Staff, before: int | None = None, pending: bool = False):
    access(auth, user, "composition")
    with auth.connect() as connection:
        rows = connection.execute(
            PRODUCT
            + " AND p.id<%s AND (NOT %s OR (p.composition_id IS NULL AND NOT p.attributeless))"
            " ORDER BY p.id DESC LIMIT 100",
            (before or 2**63 - 1, pending),
        ).fetchall()
    return [
        {
            key: row[key]
            for key in (
                "id",
                "version",
                "product_code",
                "attributeless",
                "published",
                "composition_id",
                "shopify_title",
            )
        }
        for row in rows
    ]


@router.get("/products/{product_id}")
def detail(product_id: int, auth: Auth, user: Staff):
    grants = access(auth, user, "composition")
    with database_engine(auth.config.database_url).connect() as connection:
        row = row_for(connection, product_id)
    return row | {
        "editable": workspace.allowed(user, grants, "composition", write=True)
    }


@router.get("/products/{product_id}/history")
def history(product_id: int, auth: Auth, user: Staff):
    access(auth, user, "composition")
    with auth.connect() as connection:
        return connection.execute(
            """
            SELECT pc.id,pc.computed_at,pc.code_version,pc.share_basis,pc.preset_version_id,
                   jsonb_build_object('wood',pc.wood,'fire',pc.fire,'earth',pc.earth,'metal',pc.metal,'water',pc.water) AS composition,
                   pc.id=p.composition_id AS current
            FROM product_compositions pc JOIN products p ON p.id=pc.product_id
            WHERE p.id=%s AND p.deleted_at IS NULL ORDER BY pc.id DESC LIMIT 100
        """,
            (product_id,),
        ).fetchall()


@router.get("/library")
def library_options(auth: Auth, user: Staff):
    grants = access(auth, user, "composition")
    with auth.connect() as connection:
        components = connection.execute("""
            SELECT component_no,name,dimension_refs,disabled FROM components WHERE deleted_at IS NULL ORDER BY name
        """).fetchall()
        materials = connection.execute("""
            SELECT m.id,c.component_no,m.specification,m.unit FROM materials m JOIN components c ON c.id=m.component_id
            WHERE m.deleted_at IS NULL AND c.deleted_at IS NULL ORDER BY c.name,m.id
        """).fetchall()
        presets = connection.execute("""
            SELECT p.id,p.name,v.revision,v.id AS revision_id,v.slots
            FROM presets p JOIN preset_versions v ON v.id=p.current_version_id AND v.preset_id=p.id
            WHERE p.deleted_at IS NULL ORDER BY p.name
        """).fetchall()
    for row in components:
        row["dimensions"] = [
            normalize_dimension(key) for key in row.pop("dimension_refs")
        ]
    return {
        "components": components,
        "materials": materials,
        "presets": presets,
        "can_edit": workspace.allowed(user, grants, "composition", write=True),
    }


@router.post("/presets/{preset_id}/apply", dependencies=WRITE)
def preset(preset_id: int, body: Assignment, request: Request, auth: Auth, user: Staff):
    access(auth, user, "composition")
    with (
        database_engine(auth.config.database_url)
        .connect()
        .execution_options(isolation_level="REPEATABLE READ") as connection
    ):
        lib = snapshot(connection)
    entry = next((row for row in lib.rows["presets"] if row["id"] == preset_id), None)
    if entry is None or entry["revision_id"] != body.preset_version:
        raise ApiError("operation_conflict")
    subset = product_library(lib, set(body.components.values()))
    component_keys = {
        row["component_no"] for row in subset.rows["components"] if not row["disabled"]
    }
    if (
        set(body.components) != {slot["slot"] for slot in entry["slots"]}
        or set(body.components.values()) - component_keys
    ):
        raise ApiError(
            "validation_failed", {"message": "请选择每个部件位对应的可用配件。"}
        )
    parts = run(request, apply_preset, subset, entry, body.components)
    return {
        "parts": parts,
        "preset": {key: entry[key] for key in ("id", "revision", "revision_id")},
    }


@router.post("/prefill", dependencies=WRITE)
def share_prefill(body: PrefillInput, request: Request, auth: Auth, user: Staff):
    access(auth, user, "composition")
    with auth.connect() as connection:
        materials = connection.execute(
            """
            SELECT m.id,m.specification,c.component_no FROM materials m JOIN components c ON c.id=m.component_id
            WHERE m.id=ANY(%s::bigint[]) AND m.deleted_at IS NULL AND c.deleted_at IS NULL
        """,
            (
                list(
                    {part.material for part in body.parts if part.material is not None}
                ),
            ),
        ).fetchall()
    specs = {row["id"]: row for row in materials}
    items = []
    for part in body.parts:
        item = {"slot": part.slot, "quantity": part.quantity}
        material = specs.get(part.material)
        specification = (
            material["specification"]
            if material and material["component_no"] == part.component
            else {}
        )
        item["shape"] = part.shape or specification.get("shape") or "round"
        for key in ("diameter_mm", "length_mm", "width_mm"):
            value = getattr(part, key)
            if value is None:
                try:
                    parsed = float(specification.get(key))
                    value = parsed if 0 < parsed <= 100_000 else None
                except (TypeError, ValueError):
                    value = None
            item[key] = value
        items.append(item)
    return run(request, prefill, items, body.basis, body.fixed)


@router.post("/products/{product_id}/preview", dependencies=WRITE)
def preview(product_id: int, body: Preview, request: Request, auth: Auth, user: Staff):
    access(auth, user, "composition")
    design = canonical_design(
        Design.model_validate(body.model_dump(exclude={"version"}))
    )
    with (
        database_engine(auth.config.database_url)
        .connect()
        .execution_options(isolation_level="REPEATABLE READ") as connection
    ):
        product = row_for(connection, product_id)
        if product["version"] != body.version:
            raise ApiError("operation_conflict")
        result = prepare(connection, product, design, snapshot(connection), request)
    try:
        diagnostic = {
            "precheck": run(
                request,
                design_precheck,
                result["composition"],
                result["untruncated"] if design.get("keep") else None,
            )
        }
    except ApiError as error:
        diagnostic = {"precheck_error": error.code}
    return (
        result
        | diagnostic
        | {"preview_digest": approval_digest([(product, design, result)])}
    )


def lock_workbench(unit, user):
    verify_operator(unit, user, "composition")
    unit.connection.execute(
        text(
            "SELECT pg_advisory_xact_lock(hashtextextended('orfate:library-write', 0))"
        )
    )


def publish(unit, product, design, result):
    tables = unit.service.tables
    source = design.get("preset") or {}
    reference = result["record"]
    row = unit.create(
        tables["product_compositions"],
        {
            "product_id": product["id"],
            **{key: result["composition"][key] for key in ELEMENTS},
            "structure": design,
            "untruncated": reference["untruncated_composition"],
            "references_version": {
                "references": reference["references"],
                "components": reference["components"],
                "library_version": result["library_version"],
                "materials": result["materials"],
            },
            "preset_id": source.get("id"),
            "preset_version_id": source.get("revision_id"),
            "share_basis": design["share_basis"],
            "code_version": result["code_version"],
            "computed_at": unit.now,
            "computed_by": unit.actor.record_id,
        },
    )
    changed = unit.change(
        tables["products"],
        product["id"],
        product["version"],
        {"composition_id": row["id"]},
    )
    return {
        "id": row["id"],
        "product_id": product["id"],
        "version": changed["version"],
        "composition": result["composition"],
    }


@router.post("/products/{product_id}/save", dependencies=WRITE)
def save(product_id: int, body: Save, request: Request, auth: Auth, user: Staff):
    access(auth, user, "composition", write=True)
    design = canonical_design(body.design)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "composition.save", reason=body.reason
    ) as unit:
        lock_workbench(unit, user)
        product = row_for(unit.connection, product_id, lock=True)
        if product["version"] != body.version:
            raise ApiError("operation_conflict")
        result = prepare(
            unit.connection, product, design, snapshot(unit.connection), request
        )
        if approval_digest([(product, design, result)]) != body.preview_digest:
            raise ApiError("operation_conflict")
        return publish(unit, product, design, result)


def stale_versions(library):
    return {
        "swatch": {row["swatch_no"]: 1 for row in library.rows["swatches"]},
        "tag": {str(row["id"]): row["revision"] for row in library.rows["tags"]},
        "component": {
            row["component_no"]: row["version"] for row in library.rows["components"]
        },
    }


def stale_details(product, versions):
    raw = product["references_version"]
    references = (raw if isinstance(raw, list) else (raw or {}).get("references")) or []
    components = raw.get("components", {}) if isinstance(raw, dict) else {}
    recorded = [(row["kind"], str(row["ref"]), row["revision"]) for row in references]
    recorded += [("component", key, value) for key, value in components.items()]
    return [
        {
            "kind": kind,
            "reference": key,
            "stored": previous,
            "current": versions.get(kind, {}).get(key),
        }
        for kind, key, previous in recorded
        if versions.get(kind, {}).get(key) != previous
    ]


@router.get("/stale")
def stale(auth: Auth, user: Staff, before: int | None = None):
    access(auth, user, "composition")
    with (
        database_engine(auth.config.database_url)
        .connect()
        .execution_options(isolation_level="REPEATABLE READ") as connection
    ):
        versions = stale_versions(snapshot(connection))
        rows = (
            connection.execute(
                text(
                    PRODUCT
                    + " AND p.id<:before AND p.composition_id IS NOT NULL AND NOT p.attributeless ORDER BY p.id DESC LIMIT 100"
                ),
                {"before": before or 2**63 - 1},
            )
            .mappings()
            .all()
        )
    return {
        "items": [
            {"id": row["id"], "product_code": row["product_code"], "references": found}
            for row in rows
            if (found := stale_details(row, versions))
        ],
        "next_before": rows[-1]["id"] if len(rows) == 100 else None,
    }


def batch_results(connection, ids, request, *, lock=False):
    if len(set(ids)) != len(ids) or min(ids) < 1:
        raise ApiError("validation_failed")
    lib = snapshot(connection)
    versions = stale_versions(lib)
    items = []
    for product_id in sorted(ids):
        product = row_for(connection, product_id, lock=lock)
        if not product["structure"] or not stale_details(product, versions):
            raise ApiError("operation_conflict", {"product_id": product_id})
        try:
            structure = product["structure"]
            parts = [
                part | {"slot": part.get("slot") or f"部件 {index}"}
                for index, part in enumerate(structure.get("parts", []), start=1)
            ]
            design = canonical_design(
                Design.model_validate(structure | {"parts": parts})
            )
        except ValidationError as error:
            raise ApiError(
                "validation_failed",
                {
                    "product_id": product_id,
                    "message": "旧结构缺少重算所需字段，请先打开工作台检查。",
                },
            ) from error
        result = prepare(connection, product, design, lib, request)
        items.append((product, design, result))
    return items


@router.post("/batch/preview", dependencies=WRITE)
def batch_preview(body: BatchSelection, request: Request, auth: Auth, user: Staff):
    access(auth, user, "composition", write=True)
    with (
        database_engine(auth.config.database_url)
        .connect()
        .execution_options(isolation_level="REPEATABLE READ") as connection
    ):
        items = batch_results(connection, body.product_ids, request)
    return {
        "preview_digest": approval_digest(items),
        "shopify_impacts": [],
        "items": [
            {
                "id": row["id"],
                "product_code": row["product_code"],
                "before": row["composition"],
                "after": result["composition"],
            }
            for row, _, result in items
        ],
    }


@router.post("/batch/commit", dependencies=WRITE)
def batch_commit(body: BatchSave, request: Request, auth: Auth, user: Staff):
    access(auth, user, "composition", write=True)
    service = action_service(request, auth, user, body)
    batch_no = uuid4().hex
    with service.transaction(
        Actor("staff", user["id"]),
        "composition.recalculate",
        batch_no=batch_no,
        reason=body.reason,
    ) as unit:
        lock_workbench(unit, user)
        items = batch_results(unit.connection, body.product_ids, request, lock=True)
        if approval_digest(items) != body.preview_digest:
            raise ApiError("operation_conflict")
        saved = [publish(unit, row, design, result) for row, design, result in items]
    return {"batch_no": batch_no, "items": saved, "operation_no": unit.operation_no}
