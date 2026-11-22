from decimal import Decimal
from math import isfinite
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, FiniteFloat
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.admin import workspace
from app.admin.field_access import project_fields
from app.admin.procurement_routes import MAX_UNITS, access, active, verify_operator
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin.runtime import database_engine
from app.algorithms.composition_adapter import (
    LibrarySnapshot,
    _dimension,
    component_composition,
    component_compositions,
    library_rows,
    read_library,
    spot_check,
)
from app.algorithms.engine_adapter import ELEMENTS, EngineInputError
from app.core.errors import ApiError
from app.core.service import Actor
from app.library.stock import STOCK_TOTALS

router = APIRouter(prefix="/admin/v1/library")
Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]
Positive = Annotated[FiniteFloat, Field(gt=0, le=MAX_UNITS)]


class TagInput(ConfirmedAction):
    dimension: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=100)
    composition: dict[str, Percent]
    rationale: str = Field(default="", max_length=1000)
    version: int | None = Field(default=None, gt=0)


class DimensionRef(BaseModel):
    ref: str = Field(min_length=1, max_length=100)
    weight: Positive


class ComponentInput(ConfirmedAction):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1200)
    dimension_refs: dict[str, list[DimensionRef]]
    photo_files: list[int] = Field(default_factory=list, max_length=12)
    disabled: bool = False
    version: int | None = Field(default=None, gt=0)


class MaterialInput(ConfirmedAction):
    component_id: int = Field(gt=0)
    specification: dict[str, Annotated[str, Field(max_length=120)]] = Field(
        min_length=1, max_length=25
    )
    unit: str = Field(min_length=1, max_length=25)
    warning_quantity: Decimal | None = Field(
        default=None, ge=0, le=MAX_UNITS, decimal_places=6
    )
    version: int | None = Field(default=None, gt=0)


class PresetSlot(BaseModel):
    slot: str = Field(min_length=1, max_length=40)
    share: Positive
    dims: dict[str, Annotated[FiniteFloat, Field(ge=0, le=100)]] = Field(
        min_length=1, max_length=15
    )
    quantity_range: tuple[Positive, Positive] | None = None
    size_range_mm: tuple[Positive, Positive] | None = None


class PresetInput(ConfirmedAction):
    name: str = Field(min_length=1, max_length=100)
    slots: list[PresetSlot] = Field(min_length=1, max_length=40)
    version: int | None = Field(default=None, gt=0)


XYZ = tuple[FiniteFloat, FiniteFloat, FiniteFloat]


class SpotInput(ConfirmedAction):
    samples_xyz: list[XYZ] = Field(min_length=1, max_length=80)
    version: int = Field(gt=0)


class SpotConfig(ConfirmedAction):
    threshold: FiniteFloat = Field(gt=0, le=1000)
    reminder_days: int | None = Field(default=None, ge=1, le=365)


LIST_SQL = {
    "swatches": """
        SELECT id, swatch_no, version, composition, input_levels, created_at
        FROM swatches WHERE deleted_at IS NULL
    """,
    "tags": """
        SELECT t.id, t.version, t.name, t.dimension, v.revision, v.rationale,
               jsonb_build_object('wood',v.wood,'fire',v.fire,'earth',v.earth,'metal',v.metal,'water',v.water) AS composition
        FROM tags t JOIN tag_versions v ON v.id=t.current_version_id AND v.tag_id=t.id WHERE t.deleted_at IS NULL
    """,
    "presets": """
        SELECT p.id, p.version, p.name, v.revision, v.slots
        FROM presets p JOIN preset_versions v ON v.id=p.current_version_id AND v.preset_id=p.id WHERE p.deleted_at IS NULL
    """,
}


@router.get("/records/{kind}")
def records(
    kind: Literal["swatches", "tags", "presets"],
    auth: Auth,
    user: Staff,
    before: int | None = None,
):
    access(auth, user, "library")
    with auth.connect() as connection:
        return connection.execute(
            "SELECT * FROM ("
            + LIST_SQL[kind]
            + ") r WHERE id<%s ORDER BY id DESC LIMIT 100",
            (before or 2**63 - 1,),
        ).fetchall()


@router.get("/capabilities")
def capabilities(auth: Auth, user: Staff):
    grants = access(auth, user, "library")
    return {
        "write": workspace.allowed(user, grants, "library", write=True),
        "can_set_threshold": workspace.allowed(user, grants, "system", write=True),
    }


@router.get("/tags/{tag_id}/impacts")
def tag_impacts(tag_id: int, auth: Auth, user: Staff):
    access(auth, user, "library")
    with auth.connect() as connection:
        return impacted_products(connection, tag_id)


def impacted_products(connection, tag_id):
    return connection.execute(
        """
        WITH current AS (
            SELECT DISTINCT ON (product_id) product_id, id AS composition_id, references_version
            FROM product_compositions ORDER BY product_id, computed_at DESC, id DESC
        )
        SELECT p.id, p.product_code, c.composition_id, EXISTS (
            SELECT 1 FROM jsonb_array_elements(refs.items) r
            WHERE r->>'kind'='tag' AND r->>'ref'=%s
              AND r->'revision' IS DISTINCT FROM to_jsonb(v.revision)
        ) AS stale
        FROM current c JOIN products p ON p.id=c.product_id
        JOIN tags t ON t.id=%s AND t.deleted_at IS NULL
        JOIN tag_versions v ON v.id=t.current_version_id
        CROSS JOIN LATERAL (
            SELECT CASE
                WHEN jsonb_typeof(c.references_version)='array' THEN c.references_version
                WHEN jsonb_typeof(c.references_version->'references')='array' THEN c.references_version->'references'
                ELSE '[]'::jsonb
            END AS items
        ) refs
        WHERE p.deleted_at IS NULL AND EXISTS (
            SELECT 1 FROM jsonb_array_elements(refs.items) r WHERE r->>'kind'='tag' AND r->>'ref'=%s
        ) ORDER BY p.product_code LIMIT 500
    """,
        (str(tag_id), tag_id, str(tag_id)),
    ).fetchall()


@router.get("/history/{kind}/{record_id}")
def history(kind: Literal["tags", "presets"], record_id: int, auth: Auth, user: Staff):
    access(auth, user, "library")
    queries = {
        "tags": """SELECT v.revision, v.wood, v.fire, v.earth, v.metal, v.water, v.rationale, v.created_at
                   FROM tag_versions v JOIN tags t ON t.id=v.tag_id WHERE t.id=%s AND t.deleted_at IS NULL""",
        "presets": """SELECT v.revision, v.slots, v.created_at
                      FROM preset_versions v JOIN presets p ON p.id=v.preset_id WHERE p.id=%s AND p.deleted_at IS NULL""",
    }
    with auth.connect() as connection:
        return connection.execute(
            queries[kind] + " ORDER BY revision DESC", (record_id,)
        ).fetchall()


@router.get("/components")
def components(
    request: Request,
    auth: Auth,
    user: Staff,
    dimension: str | None = None,
    element: Literal["wood", "fire", "earth", "metal", "water"] | None = None,
    in_stock: bool | None = None,
    include_disabled: bool = False,
):
    grants = access(auth, user, "library")
    dimension = normalize_dimension(dimension) if dimension else None
    editable = workspace.allowed(user, grants, "library", write=True)
    with auth.connect() as connection:
        rows = connection.execute(
            """
            SELECT c.id, c.version, c.component_no, c.name, c.dimension_refs, c.description, c.photo_files, c.disabled,
                   EXISTS (SELECT 1 FROM materials m JOIN material_batches b ON b.material_id=m.id
                           JOIN material_stock s ON s.batch_id=b.id
                           WHERE m.component_id=c.id AND s.location='production' AND s.quantity>0
                             AND m.deleted_at IS NULL AND b.deleted_at IS NULL AND s.deleted_at IS NULL) AS in_stock
            FROM components c WHERE c.deleted_at IS NULL AND (%s OR NOT c.disabled)
            ORDER BY c.name, c.id LIMIT 500
        """,
            (editable and include_disabled,),
        ).fetchall()
    selected = [
        row
        for row in rows
        if (in_stock is None or row["in_stock"] == in_stock)
        and (not dimension or dimension in row["dimension_refs"])
    ]
    return (
        component_filter(request, auth, selected, dimension, element)
        if element and selected
        else selected
    )


@router.get("/components/{component_id}/impacts")
def component_impacts(component_id: int, auth: Auth, user: Staff):
    access(auth, user, "library")
    with auth.connect() as connection:
        return connection.execute(
            """
            WITH current AS (
                SELECT DISTINCT ON (product_id) id, product_id, structure, computed_at
                FROM product_compositions ORDER BY product_id, computed_at DESC, id DESC
            )
            SELECT p.id, p.product_code, pc.id AS composition_id, (c.updated_at > pc.computed_at) AS stale
            FROM current pc JOIN products p ON p.id=pc.product_id
            JOIN components c ON c.id=%s AND c.deleted_at IS NULL
            WHERE p.deleted_at IS NULL AND EXISTS (
                SELECT 1 FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(pc.structure->'parts')='array' THEN pc.structure->'parts'
                    ELSE '[]'::jsonb END
                ) part WHERE part->>'component'=c.component_no
            ) ORDER BY p.product_code LIMIT 500
        """,
            (component_id,),
        ).fetchall()


def run_algorithm(request, function, *args):
    try:
        return request.app.state.algorithm_pool.run(function, *args)
    except EngineInputError as error:
        raise ApiError(error.code) from error
    except (KeyError, ValueError) as error:
        raise ApiError("validation_failed") from error


def component_filter(request, auth, rows, dimension, element):
    snapshot = read_library(database_engine(auth.config.database_url))
    numbers = [row["component_no"] for row in rows if not row["disabled"]]
    calculate = run_algorithm(request, component_compositions, snapshot, numbers)
    native = _dimension(dimension) if dimension else None
    return [
        row
        for row in rows
        if any(
            (not native or name == native) and max(result, key=result.get) == element
            for name, result in calculate.get(row["component_no"], {}).items()
        )
    ]


@router.get("/components/{component_id}/composition")
def get_component_composition(
    component_id: int, request: Request, auth: Auth, user: Staff
):
    grants = access(auth, user, "library")
    snapshot = read_library(database_engine(auth.config.database_url))
    component = next(
        (row for row in snapshot.rows["components"] if row["id"] == component_id), None
    )
    if not component or (
        component.get("disabled")
        and not workspace.allowed(user, grants, "library", write=True)
    ):
        raise ApiError("not_found")
    return run_algorithm(
        request, component_composition, snapshot, component["component_no"]
    )


@router.get("/materials")
def materials(
    auth: Auth,
    user: Staff,
    component_id: int | None = None,
    below_warning: bool = False,
):
    access(auth, user, "library")
    with auth.connect() as connection:
        return connection.execute(
            """
            SELECT m.id, m.version, m.component_id, c.name AS component, m.specification, m.unit, m.warning_quantity,
                   COALESCE(s.production,0) AS production, COALESCE(s.sample,0) AS sample
            FROM materials m JOIN components c ON c.id=m.component_id LEFT JOIN ("""
            + STOCK_TOTALS
            + """) s ON s.material_id=m.id
            WHERE m.deleted_at IS NULL AND c.deleted_at IS NULL AND (%s::bigint IS NULL OR m.component_id=%s)
              AND (NOT %s OR COALESCE(s.production,0)<m.warning_quantity)
            ORDER BY c.name,m.id LIMIT 500
        """,
            (component_id, component_id, below_warning),
        ).fetchall()


@router.get("/materials/{material_id}/batches")
def batches(material_id: int, auth: Auth, user: Staff):
    grants = access(auth, user, "library")
    with auth.connect() as connection:
        rows = connection.execute(
            """
            SELECT b.id, b.version, b.material_id, b.supplier_id, b.received_on,
                   b.quantity, b.unit_cost_minor, b.currency, COALESCE(b.swatch_id,l.swatch_id) AS swatch_id, b.spot_check,
                   COALESCE(b.spot_check_baseline,l.samples_xyz) IS NOT NULL AS can_check,
                   CASE WHEN l.id IS NOT NULL THEN 'linked' ELSE r.color_status END AS color_status
            FROM material_batches b LEFT JOIN purchase_receipts r ON r.material_batch_id=b.id
            LEFT JOIN material_batch_color_links l ON l.material_batch_id=b.id
            WHERE b.material_id=%s AND b.deleted_at IS NULL ORDER BY b.created_at DESC LIMIT 100
        """,
            (material_id,),
        ).fetchall()
    return [project_fields(row, fields=row, granted=grants) for row in rows]


def edit_unit(unit, user, module="library"):
    verify_operator(unit, user, module)
    unit.connection.execute(
        text(
            "SELECT pg_advisory_xact_lock(hashtextextended('orfate:library-write', 0))"
        )
    )


def update_record(unit, name, record_id, version, values):
    table = unit.service.tables[name]
    if record_id is None:
        if version is not None:
            raise ApiError("validation_failed")
        return unit.create(table, values)
    previous = active(unit, name, record_id)
    if previous["version"] != version:
        raise ApiError("operation_conflict")
    return unit.change(table, record_id, version, values)


def new_revision(unit, name, record_id, version, main, revision):
    base = update_record(unit, name, record_id, version, main)
    table = unit.service.tables[
        {"tags": "tag_versions", "presets": "preset_versions"}[name]
    ]
    old_id = base["current_version_id"]
    old = active(unit, table.name, old_id, lock=False) if old_id else None
    entry = unit.create(
        table,
        {
            "tag_id" if name == "tags" else "preset_id": base["id"],
            "revision": old["revision"] + 1 if old else 1,
            **revision,
        },
    )
    changed = unit.change(
        unit.service.tables[name],
        base["id"],
        base["version"],
        {"current_version_id": entry["id"]},
    )
    return {
        "id": changed["id"],
        "version": changed["version"],
        "revision": entry["revision"],
    }


def normalize_dimension(value):
    try:
        return _dimension(value.strip())
    except ValueError as error:
        raise ApiError("validation_failed") from error


@router.post("/tags", dependencies=WRITE)
@router.post("/tags/{record_id}", dependencies=WRITE)
def save_tag(
    body: TagInput,
    request: Request,
    auth: Auth,
    user: Staff,
    record_id: int | None = None,
):
    access(auth, user, "library", write=True)
    dimension = normalize_dimension(body.dimension)
    if (
        dimension == "颜色"
        or not body.name.strip()
        or set(body.composition) != set(ELEMENTS)
        or sum(body.composition.values()) != 100
    ):
        raise ApiError("validation_failed")
    service = action_service(request, auth, user, body)
    try:
        with service.transaction(
            Actor("staff", user["id"]), "library.tag", reason=body.reason
        ) as unit:
            edit_unit(unit, user)
            if (
                record_id is not None
                and normalize_dimension(active(unit, "tags", record_id)["dimension"])
                != dimension
            ):
                raise ApiError("validation_failed")
            return new_revision(
                unit,
                "tags",
                record_id,
                body.version,
                {"name": body.name.strip(), "dimension": dimension},
                body.composition | {"rationale": body.rationale.strip()},
            )
    except IntegrityError as error:
        raise ApiError("operation_conflict") from error


def preset_slots(body):
    slots = []
    for slot in body.slots:
        dims = {normalize_dimension(key): value for key, value in slot.dims.items()}
        if (
            not slot.slot.strip()
            or len(dims) != len(slot.dims)
            or not any(dims.values())
        ):
            raise ApiError("validation_failed")
        for limits in (slot.quantity_range, slot.size_range_mm):
            if limits and limits[0] > limits[1]:
                raise ApiError("validation_failed")
        slots.append(
            slot.model_dump(mode="json", exclude_none=True)
            | {"slot": slot.slot.strip(), "dims": dims}
        )
    if len({slot["slot"] for slot in slots}) != len(slots):
        raise ApiError("validation_failed")
    return slots


@router.post("/presets", dependencies=WRITE)
@router.post("/presets/{record_id}", dependencies=WRITE)
def save_preset(
    body: PresetInput,
    request: Request,
    auth: Auth,
    user: Staff,
    record_id: int | None = None,
):
    access(auth, user, "library", write=True)
    if not body.name.strip():
        raise ApiError("validation_failed")
    slots = preset_slots(body)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "library.preset", reason=body.reason
    ) as unit:
        edit_unit(unit, user)
        return new_revision(
            unit,
            "presets",
            record_id,
            body.version,
            {"name": body.name.strip()},
            {"slots": slots},
        )


def component_refs(body):
    refs = {}
    if not 1 <= len(body.dimension_refs) <= 15:
        raise ApiError("validation_failed")
    for name, entries in body.dimension_refs.items():
        dim = normalize_dimension(name)
        if (
            not 1 <= len(entries) <= 30
            or dim in refs
            or len({entry.ref for entry in entries}) != len(entries)
        ):
            raise ApiError("validation_failed")
        refs[dim] = [[entry.ref, entry.weight] for entry in entries]
    return refs


@router.post("/components", dependencies=WRITE)
@router.post("/components/{record_id}", dependencies=WRITE)
def save_component(
    body: ComponentInput,
    request: Request,
    auth: Auth,
    user: Staff,
    record_id: int | None = None,
):
    access(auth, user, "library", write=True)
    if not body.name.strip():
        raise ApiError("validation_failed")
    refs = component_refs(body)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "library.component", reason=body.reason
    ) as unit:
        edit_unit(unit, user)
        for media in set(body.photo_files):
            active(unit, "media_files", media, lock=False)
        values = {
            "name": body.name.strip(),
            "description": body.description,
            "photo_files": sorted(set(body.photo_files)),
            "dimension_refs": refs,
            "disabled": body.disabled,
        }
        if record_id is None:
            values["component_no"] = "CP-" + uuid4().hex.upper()
        row = update_record(unit, "components", record_id, body.version, values)
        result = run_algorithm(
            request,
            component_composition,
            LibrarySnapshot(uuid4().hex, library_rows(unit.connection)),
            row["component_no"],
        )
    return {"id": row["id"], "version": row["version"], "composition": result}


@router.post("/materials", dependencies=WRITE)
@router.post("/materials/{record_id}", dependencies=WRITE)
def save_material(
    body: MaterialInput,
    request: Request,
    auth: Auth,
    user: Staff,
    record_id: int | None = None,
):
    access(auth, user, "library", write=True)
    if not body.unit.strip():
        raise ApiError("validation_failed")
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "library.material", reason=body.reason
    ) as unit:
        edit_unit(unit, user)
        active(unit, "components", body.component_id)
        if (
            record_id is not None
            and active(unit, "materials", record_id)["component_id"]
            != body.component_id
        ):
            raise ApiError("validation_failed")
        row = update_record(
            unit,
            "materials",
            record_id,
            body.version,
            {
                "component_id": body.component_id,
                "specification": body.specification,
                "unit": body.unit.strip(),
                "warning_quantity": body.warning_quantity,
            },
        )
    return {"id": row["id"], "version": row["version"]}


@router.get("/spot-check/settings")
def spot_config(auth: Auth, user: Staff):
    access(auth, user, "library")
    with auth.connect() as connection:
        rows = connection.execute("""
            SELECT setting_key, value FROM settings WHERE deleted_at IS NULL
            AND setting_key IN ('color.spot_check_threshold', 'color.spot_check_reminder_days')
        """).fetchall()
    config = {row["setting_key"]: row["value"] for row in rows}
    return {
        "threshold": config.get("color.spot_check_threshold", 5),
        "reminder_days": config.get("color.spot_check_reminder_days"),
    }


@router.post("/spot-check/settings", dependencies=WRITE)
def spot_settings(body: SpotConfig, request: Request, auth: Auth, user: Staff):
    access(auth, user, "system", write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "library.spot_settings", reason=body.reason
    ) as unit:
        edit_unit(unit, user, "system")
        table = service.tables["settings"]
        config = {"color.spot_check_threshold": body.threshold}
        if "reminder_days" in body.model_fields_set:
            config["color.spot_check_reminder_days"] = body.reminder_days
        for key, value in config.items():
            row = (
                unit.connection.execute(
                    text(
                        "SELECT id,version FROM settings WHERE setting_key=:key FOR UPDATE"
                    ),
                    {"key": key},
                )
                .mappings()
                .first()
            )
            values = {
                "value": value,
                "modified_at": unit.now,
                "modified_by": user["id"],
            }
            if row:
                unit.change(table, row["id"], row["version"], values)
            else:
                unit.create(table, values | {"setting_key": key})
    return {"threshold": body.threshold, "reminder_days": body.reminder_days}


@router.post("/batches/{batch_id}/spot-check", dependencies=WRITE)
def check_batch(
    batch_id: int, body: SpotInput, request: Request, auth: Auth, user: Staff
):
    access(auth, user, "library", write=True)
    if any(not 0 <= value <= 1000 for sample in body.samples_xyz for value in sample):
        raise ApiError("validation_failed")
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "library.spot_check", reason=body.reason
    ) as unit:
        edit_unit(unit, user)
        batch = active(unit, "material_batches", batch_id)
        baseline = batch["spot_check_baseline"] or unit.connection.scalar(
            text(
                "SELECT samples_xyz FROM material_batch_color_links WHERE material_batch_id=:batch"
            ),
            {"batch": batch_id},
        )
        if batch["version"] != body.version or not baseline:
            raise ApiError("operation_conflict")
        threshold = unit.connection.scalar(
            text(
                "SELECT value FROM settings WHERE setting_key='color.spot_check_threshold' AND deleted_at IS NULL"
            )
        )
        result = run_algorithm(
            request,
            spot_check,
            baseline,
            body.samples_xyz,
            threshold,
        )
        if not all(isfinite(value) for value in result["delta_e"]):
            raise ApiError("validation_failed")
        unit.change(
            service.tables["material_batches"],
            batch_id,
            body.version,
            {
                "spot_checked_at": unit.now,
                "spot_check": result
                | {
                    "samples_xyz": [list(sample) for sample in body.samples_xyz],
                    "checked_at": unit.now.isoformat(),
                    "checked_by": user["id"],
                },
            },
        )
    return result
