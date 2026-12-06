from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select, text

from app.admin.procurement_routes import access, verify_operator
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin.workspace import allowed
from app.core.errors import ApiError
from app.core.service import Actor
from app.reading_ai.workflow import enabled, kick, timeout_seconds

router = APIRouter(prefix="/admin/v1/system/reading-ai")
Draft = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]


class FallbackCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default: Draft
    robust: Draft
    uncertain: Draft
    no_current: Draft


class CopyInput(ConfirmedAction):
    provider: Literal["fixture", "fallback", "openai"]
    model: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9._:/-]{1,128}$")]
    prompt: Draft
    fallback_copy: FallbackCopy


class ActivationInput(ConfirmedAction):
    expected_active_id: int = Field(gt=0)


class RetryInput(ConfirmedAction):
    lang: Literal["en", "zh"] = "en"


@router.get("")
def dashboard(auth: Auth, user: Staff):
    grants = access(auth, user, "system")
    with auth.connect() as connection:
        versions = connection.execute("""
            SELECT id,created_at,provider,model,prompt,fallback_copy,active
            FROM ai_copy_versions ORDER BY id DESC
        """).fetchall()
        failures = connection.execute("""
            SELECT r.public_id AS reading_id,t.lang,t.model,t.copy_version_id,t.generated_at,
                (t.inputs_enc IS NOT NULL AND NOT t.retry_used) AS can_retry
            FROM reading_texts t JOIN readings r ON r.id=t.reading_id
            WHERE t.status='fallback' AND t.deadline_at IS NOT NULL
            ORDER BY t.generated_at DESC LIMIT 30
        """).fetchall()
        calls = connection.execute("""
            SELECT purpose,provider,model,copy_version_id,input_fields,started_at,elapsed_ms,outcome
            FROM ai_call_logs ORDER BY started_at DESC LIMIT 30
        """).fetchall()
    return {
        "versions": versions,
        "failures": failures,
        "calls": calls,
        "can_edit": allowed(user, grants, "system", write=True),
    }


@router.post("/versions", dependencies=WRITE)
def create_version(body: CopyInput, request: Request, auth: Auth, user: Staff):
    access(auth, user, "system", write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "ai.copy.create", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "system")
        values = body.model_dump(
            include={"provider", "model", "prompt", "fallback_copy"}
        )
        if "\x00" in body.prompt or any(
            "\x00" in value for value in values["fallback_copy"].values()
        ):
            raise ApiError("validation_failed")
        row = unit.create(unit.service.tables["ai_copy_versions"], values)
    return {"id": row["id"]}


@router.post("/versions/{version_id}/activate", dependencies=WRITE)
def activate(
    version_id: int, body: ActivationInput, request: Request, auth: Auth, user: Staff
):
    access(auth, user, "system", write=True)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "ai.copy.activate", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "system")
        unit.connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('ai.reading.copy',0))")
        )
        table = unit.service.tables["ai_copy_versions"]
        active = (
            unit.connection.execute(select(table).where(table.c.active))
            .mappings()
            .one()
        )
        if active["id"] != body.expected_active_id:
            raise ApiError("operation_conflict")
        selected = unit.record(table, version_id, lock=True)
        if selected is None:
            raise ApiError("not_found")
        if not selected["active"]:
            unit.change(table, active["id"], active["version"], {"active": False})
            unit.change(table, selected["id"], selected["version"], {"active": True})
    return {"id": version_id, "active": True}


@router.post("/readings/{reading_id}/retry", dependencies=WRITE)
def retry_reading(
    reading_id: UUID, body: RetryInput, request: Request, auth: Auth, user: Staff
):
    access(auth, user, "system", write=True)
    if not enabled():
        raise ApiError("service_paused")
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "ai.reading.retry", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "system")
        row = (
            unit.connection.execute(
                text("""
            SELECT t.id,t.version,t.status,t.retry_used,t.generation,(t.inputs_enc IS NOT NULL) AS has_inputs
            FROM reading_texts t JOIN readings r ON r.id=t.reading_id
            WHERE r.public_id=:reading AND t.lang=:lang FOR UPDATE OF t
        """),
                {"reading": reading_id, "lang": body.lang},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ApiError("not_found")
        if row["status"] != "fallback" or row["retry_used"] or not row["has_inputs"]:
            raise ApiError("operation_conflict")
        unit.change(
            unit.service.tables["reading_texts"],
            row["id"],
            row["version"],
            {
                "status": "queued",
                "body": "",
                "deadline_at": unit.now + timedelta(seconds=timeout_seconds()),
                "generation": row["generation"] + 1,
                "retry_used": True,
                "job_token": None,
            },
        )
    kick()
    return {"status": "queued"}
