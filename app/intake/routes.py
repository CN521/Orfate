import base64
import hashlib
import json
import os
from datetime import datetime
from functools import cache
from typing import Annotated, Literal
from uuid import UUID

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, Header, Request
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    ValidationError,
)
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.admin.runtime import KmsMaster, RuntimeKeys, database_engine
from app.algorithms.composition_adapter import _dimension, calculate_color
from app.algorithms.engine_adapter import EngineInputError
from app.core.crypto import Envelope
from app.core.errors import ApiError
from app.core.service import Actor, ServiceLayer
from app.intake.images import jpeg_preview, store_image
from app.pieces.numbering import PieceNumber

router = APIRouter(prefix="/intake/v1")
NAMES = {
    "swatches",
    "tags",
    "tag_versions",
    "components",
    "materials",
    "media_files",
    "material_batch_color_links",
    "piece_photos",
}
Number = Annotated[FiniteFloat, Field(ge=0, le=1000)]
Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")]


class BatchCreate(BaseModel):
    batch_no: UUID
    kind: Literal["color", "component", "piece_photo"]


class RowList(BaseModel):
    entries: list[dict] = Field(min_length=1, max_length=100)


class FileInput(BaseModel):
    data: str = Field(max_length=2_666_668)


class CommitInput(BaseModel):
    preview_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[UUID] = Field(default_factory=list, max_length=5)


class ColorEntry(Entry):
    swatch_no: Code
    material_batch_id: int | None = Field(default=None, gt=0)
    samples_xyz: list[tuple[Number, Number, Number]] = Field(min_length=1, max_length=5)
    layers: list[Literal["red", "yellow", "green", "blue", "white", "black"]] = Field(
        min_length=1, max_length=3
    )


class MaterialEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    specification: dict[str, str] = Field(min_length=1, max_length=20)
    unit: str = Field(min_length=1, max_length=24)


class ComponentEntry(Entry):
    component_no: Code
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)
    dimension_refs: dict[
        str, list[tuple[Code, Annotated[FiniteFloat, Field(gt=0, le=1000)]]]
    ] = Field(min_length=1, max_length=15)
    materials: list[MaterialEntry] = Field(default_factory=list, max_length=30)


class PiecePhotoEntry(Entry):
    piece_no: PieceNumber
    files: list[UUID] = Field(min_length=1, max_length=5)
    taken_at: AwareDatetime | None = None


@cache
def runtime():
    try:
        engine = database_engine(os.environ["ORFATE_INTAKE_DATABASE_URL"])
        keys = RuntimeKeys(
            {"snapshot": json.loads(os.environ["ORFATE_ADMIN_SNAPSHOT_KEYS"])}
        )
        cipher = Envelope(KmsMaster(os.environ["ORFATE_ADMIN_DATA_KEY_ARN"]), keys)
    except (KeyError, ValueError, TypeError) as error:
        raise ApiError("service_paused") from error
    return ServiceLayer.from_database(engine, cipher, NAMES)


Runtime = Annotated[ServiceLayer, Depends(runtime)]


def bearer(authorization: Annotated[str | None, Header()] = None):
    if (
        not authorization
        or not authorization.startswith("Bearer ")
        or len(authorization) != 50
    ):
        raise ApiError("login_required")
    return hashlib.sha256(authorization[7:].encode()).digest()


Bearer = Annotated[bytes, Depends(bearer)]


def actor(connection, digest):
    staff_id = connection.scalar(
        text("SELECT intake_actor(:digest)"), {"digest": digest}
    )
    if staff_id is None:
        raise ApiError("login_required")
    return staff_id


def get_batch(connection, digest, batch_no):
    staff_id = actor(connection, digest)
    row = (
        connection.execute(
            text("""
        SELECT * FROM intake_batches WHERE batch_no=:batch AND staff_id=:owner FOR UPDATE
    """),
            {"batch": str(batch_no), "owner": staff_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise ApiError("not_found")
    return row


def mutable(row):
    if row["result"] is not None:
        raise ApiError("operation_conflict")


@router.post("/batches")
def create_batch(body: BatchCreate, service: Runtime, digest: Bearer):
    with service.engine.begin() as connection:
        owner = actor(connection, digest)
        connection.execute(
            text("""
            INSERT INTO intake_batches (batch_no,staff_id,kind) VALUES (:batch,:owner,:kind)
            ON CONFLICT (batch_no) DO NOTHING
        """),
            {"batch": str(body.batch_no), "owner": owner, "kind": body.kind},
        )
        row = get_batch(connection, digest, body.batch_no)
        if row["kind"] != body.kind:
            raise ApiError("idempotency_conflict")
    return {"batch_no": str(body.batch_no), "committed": row["result"] is not None}


@router.put("/batches/{batch_no}/entries")
def set_entries(batch_no: UUID, body: RowList, service: Runtime, digest: Bearer):
    try:
        entries = json.dumps(body.entries, allow_nan=False)
    except ValueError as error:
        raise ApiError("validation_failed") from error
    if len(entries.encode()) > 256_000:
        raise ApiError("validation_failed")
    with service.engine.begin() as connection:
        mutable(get_batch(connection, digest, batch_no))
        connection.execute(
            text("""
            UPDATE intake_batches SET entries=CAST(:entries AS jsonb), version=version+1, preview_digest=NULL
            WHERE batch_no=:batch AND entries IS DISTINCT FROM CAST(:entries AS jsonb)
        """),
            {
                "entries": entries,
                "batch": str(batch_no),
            },
        )
    return {"uploaded": len(body.entries)}


@router.put("/batches/{batch_no}/files/{file_no}")
def set_file(
    batch_no: UUID, file_no: UUID, body: FileInput, service: Runtime, digest: Bearer
):
    with service.engine.begin() as connection:
        row = get_batch(connection, digest, batch_no)
        mutable(row)
        try:
            image = jpeg_preview(
                base64.b64decode(body.data, validate=True),
                dimensions=640 if row["kind"] == "color" else 1600,
            )
        except ValueError as error:
            raise ApiError("validation_failed") from error
        existing = connection.execute(
            text("""
            SELECT checksum FROM intake_files WHERE batch_no=:batch AND file_no=:file
        """),
            {"batch": str(batch_no), "file": str(file_no)},
        ).scalar_one_or_none()
        if existing is not None:
            if existing != hashlib.sha256(image).hexdigest():
                raise ApiError("idempotency_conflict")
        else:
            try:
                checksum, path = store_image(
                    str(batch_no),
                    str(file_no),
                    image,
                    piece_photo=row["kind"] == "piece_photo",
                )
            except (RuntimeError, OSError, BotoCoreError, ClientError) as error:
                raise ApiError("service_paused") from error
            connection.execute(
                text("""
                INSERT INTO intake_files (batch_no,file_no,checksum,object_path) VALUES (:batch,:file,:checksum,:path)
            """),
                {
                    "batch": str(batch_no),
                    "file": str(file_no),
                    "checksum": checksum,
                    "path": path,
                },
            )
            connection.execute(
                text("""
                UPDATE intake_batches SET version=version+1, preview_digest=NULL WHERE batch_no=:batch
            """),
                {"batch": str(batch_no)},
            )
    return {"file_no": str(file_no)}


def validate_component(connection, entry):
    normalized = {}
    if not entry.name.strip() or any(not row.unit.strip() for row in entry.materials):
        raise ValueError("invalid_component")
    for dimension, refs in entry.dimension_refs.items():
        key = _dimension(dimension)
        if (
            key in normalized
            or not 1 <= len(refs) <= 30
            or len({ref for ref, _ in refs}) != len(refs)
        ):
            raise ValueError("invalid_references")
        for reference, _ in refs:
            if key == "颜色":
                existing = connection.scalar(
                    text(
                        "SELECT id FROM swatches WHERE swatch_no=:ref AND deleted_at IS NULL"
                    ),
                    {"ref": reference},
                )
                if existing is None:
                    raise ValueError("unknown_swatch")
            else:
                existing = connection.scalar(
                    text("""
                    SELECT t.dimension FROM tags t JOIN tag_versions v ON v.id=t.current_version_id
                    WHERE t.id::text=:ref AND t.deleted_at IS NULL
                """),
                    {"ref": reference},
                )
                if existing is None or _dimension(existing) != key:
                    raise ValueError("unknown_tag")
        normalized[key] = [list(ref) for ref in refs]
    return normalized


def inspect_entries(connection, row, request, digest):
    prepared, errors = [], []
    files = {
        entry["file_no"]: dict(entry)
        for entry in connection.execute(
            text(
                "SELECT file_no, checksum, object_path FROM intake_files WHERE batch_no=:batch"
            ),
            {"batch": row["batch_no"]},
        ).mappings()
    }
    if not row["entries"]:
        raise ApiError("validation_failed", {"rows": []})
    targets = {}
    if row["kind"] == "piece_photo":
        candidates = {
            entry["piece_no"]
            for entry in row["entries"]
            if isinstance(entry.get("piece_no"), str) and len(entry["piece_no"]) <= 52
        }
        targets = {
            target["piece_no"]: dict(target)
            for target in connection.execute(
                text(
                    "SELECT * FROM intake_piece_targets(:ticket,CAST(:codes AS text[]))"
                ),
                {"ticket": digest, "codes": sorted(candidates)},
            ).mappings()
        }
    seen_codes, seen_files, seen_targets = set(), set(), set()
    for index, item in enumerate(row["entries"], start=1):
        try:
            if row["kind"] == "color":
                entry = ColorEntry.model_validate(item)
                code = entry.swatch_no
                query = "SELECT id FROM swatches WHERE swatch_no=:code"
            elif row["kind"] == "component":
                entry = ComponentEntry.model_validate(item)
                code = entry.component_no
                query = "SELECT id FROM components WHERE component_no=:code"
            else:
                entry = PiecePhotoEntry.model_validate(item)
                code = entry.piece_no
                query = None
                if code not in targets:
                    raise ValueError("invalid_piece_target")
            if code in seen_codes or (
                query and connection.scalar(text(query), {"code": code}) is not None
            ):
                raise ValueError("duplicate_code")
            seen_codes.add(code)
            ids = [str(file_id) for file_id in entry.files]
            if (
                len(set(ids)) != len(ids)
                or set(ids) - files.keys()
                or set(ids) & seen_files
            ):
                raise ValueError("invalid_files")
            seen_files.update(ids)
            data = entry.model_dump(mode="json", exclude={"files"})
            if row["kind"] == "color":
                target = entry.material_batch_id
                if target is not None:
                    if target in seen_targets or not connection.scalar(
                        text("SELECT intake_color_target(:target)"), {"target": target}
                    ):
                        raise ValueError("invalid_color_target")
                    seen_targets.add(target)
                result = request.app.state.algorithm_pool.run(
                    calculate_color, entry.samples_xyz, entry.layers
                )
                data["color"] = result
            elif row["kind"] == "component":
                data["dimension_refs"] = validate_component(connection, entry)
            else:
                if any(
                    not files[file_id]["object_path"].startswith("intake/piece-photos/")
                    for file_id in ids
                ):
                    raise ValueError("invalid_files")
                data.update(targets[code])
            prepared.append(data | {"files": [files[f] for f in ids]})
        except ValidationError as error:
            errors.append(
                {
                    "row": index,
                    "code": "invalid_fields",
                    "fields": [
                        str(item["loc"][0]) for item in error.errors() if item["loc"]
                    ],
                }
            )
        except EngineInputError as error:
            raise ApiError(error.code) from error
        except (ValueError, KeyError, ArithmeticError) as error:
            known = str(error)
            errors.append(
                {
                    "row": index,
                    "code": known
                    if known
                    in {
                        "duplicate_code",
                        "invalid_files",
                        "invalid_component",
                        "invalid_references",
                        "unknown_swatch",
                        "unknown_tag",
                        "invalid_color_target",
                        "invalid_piece_target",
                    }
                    else "invalid_measurement",
                }
            )
    if errors:
        raise ApiError("validation_failed", {"rows": errors})
    return prepared


def preview_digest(row, prepared):
    content = json.dumps(
        [row["batch_no"], row["version"], prepared], sort_keys=True, allow_nan=False
    )
    return hashlib.sha256(content.encode()).hexdigest()


@router.post("/batches/{batch_no}/preview")
def preview(batch_no: UUID, request: Request, service: Runtime, digest: Bearer):
    with service.engine.begin() as connection:
        row = get_batch(connection, digest, batch_no)
        if row["result"] is not None:
            return {
                "already_committed": True,
                "preview_digest": row["preview_digest"],
                "result": row["result"],
            }
        prepared = inspect_entries(connection, row, request, digest)
        signature = preview_digest(row, prepared)
        connection.execute(
            text("""
            UPDATE intake_batches SET preview_digest=:signature WHERE batch_no=:batch
        """),
            {"signature": signature, "batch": str(batch_no)},
        )
    return {
        "entries": [
            {
                key: value
                for key, value in item.items()
                if key not in {"piece_id", "piece_version"}
            }
            | {"files": [file["file_no"] for file in item["files"]]}
            for item in prepared
        ],
        "preview_digest": signature,
    }


def publish_entry(unit, kind, entry, digest, batch_no):
    tables = unit.service.tables
    if kind == "piece_photo":
        return publish_piece_photos(unit, entry, digest, batch_no)
    media = [
        unit.create(
            tables["media_files"],
            {
                "object_path": image["object_path"],
                "checksum": image["checksum"],
                "type": "intake_reference" if kind == "color" else "component_photo",
                "visibility": "private",
            },
        )["id"]
        for image in entry["files"]
    ]
    if kind == "color":
        calculated = entry["color"]
        row = unit.create(
            tables["swatches"],
            {
                "swatch_no": entry["swatch_no"],
                "samples_xyz": entry["samples_xyz"],
                "input_levels": entry["layers"],
                "composition": calculated["composition"],
                "audit": calculated | {"reference_media": media},
                "created_by": unit.actor.record_id,
                "source_file_path": entry["files"][0]["object_path"] if media else None,
            },
        )
        if entry["material_batch_id"] is not None:
            unit.create(
                tables["material_batch_color_links"],
                {
                    "material_batch_id": entry["material_batch_id"],
                    "swatch_id": row["id"],
                    "samples_xyz": entry["samples_xyz"],
                },
            )
        return {
            "id": row["id"],
            "swatch_no": row["swatch_no"],
            "composition": row["composition"],
        }
    row = unit.create(
        tables["components"],
        {
            "component_no": entry["component_no"],
            "name": entry["name"].strip(),
            "description": entry["description"],
            "dimension_refs": entry["dimension_refs"],
            "photo_files": media,
        },
    )
    for material in entry["materials"]:
        unit.create(tables["materials"], material | {"component_id": row["id"]})
    return {"id": row["id"], "component_no": row["component_no"]}


def publish_piece_photos(unit, entry, digest, batch_no):
    tables = unit.service.tables
    photo_ids = []
    captured = (
        datetime.fromisoformat(entry["taken_at"]) if entry["taken_at"] else unit.now
    )
    for image in entry["files"]:
        media = unit.create(
            tables["media_files"],
            {
                "object_path": image["object_path"],
                "checksum": image["checksum"],
                "type": "piece_photo",
                "visibility": "private",
                "record_type": "piece",
                "record_id": entry["piece_id"],
            },
        )
        values = {
            "piece_id": entry["piece_id"],
            "file_id": media["id"],
            "taken_at": captured,
        }
        photo_id = unit.connection.scalar(
            text("""
            SELECT intake_add_piece_photo(:ticket,:batch,:file,:piece_id,:file_id,:taken_at)
        """),
            values | {"ticket": digest, "batch": batch_no, "file": image["file_no"]},
        )
        if photo_id is None:
            raise ApiError("operation_conflict")
        unit._record_change(
            tables["piece_photos"],
            None,
            values | {"id": photo_id, "version": 1},
            values,
        )
        photo_ids.append(photo_id)
    return {"piece_no": entry["piece_no"], "photo_ids": photo_ids}


@router.post("/batches/{batch_no}/commit")
def commit(
    batch_no: UUID,
    body: CommitInput,
    request: Request,
    service: Runtime,
    digest: Bearer,
):
    with service.engine.begin() as connection:
        owner = actor(connection, digest)
    try:
        with service.transaction(
            Actor("staff", owner),
            "intake.commit",
            batch_no=str(batch_no),
            reason="intake",
        ) as unit:
            row = get_batch(unit.connection, digest, batch_no)
            if body.preview_digest != row["preview_digest"]:
                raise ApiError("operation_conflict")
            if row["result"] is not None:
                return row["result"]
            prepared = inspect_entries(unit.connection, row, request, digest)
            if preview_digest(row, prepared) != body.preview_digest:
                raise ApiError("operation_conflict")
            result = {
                "batch_no": str(batch_no),
                "created": [
                    publish_entry(unit, row["kind"], item, digest, row["batch_no"])
                    for item in prepared
                ],
            }
            unit.connection.execute(
                text("""
                UPDATE intake_batches SET result=CAST(:result AS jsonb) WHERE batch_no=:batch
            """),
                {"result": json.dumps(result), "batch": str(batch_no)},
            )
    except IntegrityError as error:
        raise ApiError("operation_conflict") from error
    return result
