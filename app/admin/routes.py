import hashlib
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from redis import Redis

from app.admin import workspace
from app.admin.auth import (
    DEVICE_COOKIE,
    SECURITY_ALERTS,
    SESSION_COOKIE,
    AdminAuth,
    get_auth,
)
from app.admin.runtime import action_service as configured_action_service
from app.admin.runtime import configured_lookup
from app.core.config import celery_broker_url
from app.core.emergency import EmergencyStop
from app.core.errors import ApiError
from app.core.service import Actor, WriteConflict
from app.core.trace import append_event, authenticate_context, request_trace
from app.shopify.reversal import ReversalConflict

router = APIRouter(prefix="/admin/v1")
Auth = Annotated[AdminAuth, Depends(get_auth)]
Ticket = Annotated[str, StringConstraints(min_length=43, max_length=43)]


class PasswordInput(BaseModel):
    account: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=1024)
    preferred: Literal["totp", "webauthn"] | None = None


class FactorInput(BaseModel):
    challenge: Ticket
    proof: dict


class ConfirmedAction(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)
    reauthentication: Ticket


class SearchInput(BaseModel):
    term: str = Field(min_length=1, max_length=120)


class IntakeTicketInput(BaseModel):
    reauthentication: Ticket


def require_origin(request: Request, auth: Auth):
    request_trace.get()["auth"] = auth
    if request.headers.get("origin") != auth.config.origin:
        raise ApiError("forbidden")


def staff(request: Request, auth: Auth):
    request_trace.get()["auth"] = auth
    user = auth.session(request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise ApiError("login_required")
    authenticate_context(
        user["id"],
        auth.config.mfa_key,
        user["token_hash"],
        request.cookies.get(DEVICE_COOKIE),
        request.client.host if request.client else None,
    )
    return user


Staff = Annotated[dict, Depends(staff)]
WRITE = [Depends(require_origin)]


@router.post("/auth/intake-token", dependencies=WRITE)
def issue_intake_token(body: IntakeTicketInput, auth: Auth, user: Staff):
    with auth.connect() as connection:
        if user[
            "level"
        ] != "super_admin" and "intake.submit" not in workspace.permissions(
            connection, user
        ):
            raise ApiError("forbidden")
    if not auth.consume_reauth(user, body.reauthentication):
        raise ApiError("reauthentication_required")
    token = secrets.token_urlsafe(32)
    with auth.connect() as connection:
        connection.execute(
            "DELETE FROM intake_tokens WHERE staff_id=%s AND expires_at<=now()",
            (user["id"],),
        )
        connection.execute(
            "INSERT INTO intake_tokens VALUES (%s,%s,%s,now()+interval '1 hour')",
            (hashlib.sha256(token.encode()).digest(), user["id"], user["version"]),
        )
        append_event(connection, "staff", user["id"], "auth.intake_token")
    return {"token": token, "expires_in": 3600}


@router.post("/auth/login", dependencies=WRITE)
def login(body: PasswordInput, auth: Auth):
    result = auth.sign_in(body.account, body.password, body.preferred)
    if result is None:
        raise ApiError("login_required")
    return result


@router.post("/auth/verify", dependencies=WRITE)
def verify(body: FactorInput, request: Request, response: Response, auth: Auth):
    result = auth.verify(
        body.challenge,
        body.proof,
        request.cookies.get(SESSION_COOKIE),
        request.cookies.get(DEVICE_COOKIE),
        request.client.host if request.client else "unknown",
    )
    if result is None:
        raise ApiError("login_required")
    if "reauthentication" in result:
        return result
    for name, value, maximum_age in (
        (SESSION_COOKIE, result["session"], 8 * 60 * 60),
        (DEVICE_COOKIE, result["device"], 90 * 24 * 60 * 60),
    ):
        response.set_cookie(
            name,
            value,
            max_age=maximum_age,
            secure=True,
            httponly=True,
            samesite="strict",
        )
    return {"authenticated": True}


@router.get("/auth/session")
def session(user: Staff):
    return {"account": user["account"], "level": user["level"]}


@router.post("/auth/reauth", dependencies=WRITE)
def reauthenticate(request: Request, auth: Auth):
    user = auth.session(request.cookies.get(SESSION_COOKIE))
    if user:
        authenticate_context(
            user["id"],
            auth.config.mfa_key,
            user["token_hash"],
            request.cookies.get(DEVICE_COOKIE),
            request.client.host if request.client else None,
        )
    result = auth.start_reauth(request.cookies.get(SESSION_COOKIE))
    if result is None:
        raise ApiError("login_required")
    return result


@router.post("/auth/logout", dependencies=WRITE)
def logout(request: Request, response: Response, auth: Auth):
    user = auth.session(request.cookies.get(SESSION_COOKIE))
    if user:
        authenticate_context(
            user["id"],
            auth.config.mfa_key,
            user["token_hash"],
            request.cookies.get(DEVICE_COOKIE),
            request.client.host if request.client else None,
        )
    auth.sign_out(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(
        SESSION_COOKIE, secure=True, httponly=True, samesite="strict"
    )
    return {"authenticated": False}


@router.get("/workspace")
def dashboard(auth: Auth, request: Request, passive: bool = False):
    user = auth.session(request.cookies.get(SESSION_COOKIE), touch=not passive)
    if user is None:
        raise ApiError("login_required")
    return workspace.dashboard(auth, user)


@router.post("/search", dependencies=WRITE)
def search(auth: Auth, user: Staff, body: SearchInput, request: Request):
    def keys():
        return getattr(request.app.state, "admin_lookup", None) or configured_lookup()

    return workspace.search(auth, user, body.term.strip(), keys)


def action_service(request, auth, user, body, *, hardware=False):
    if not body.reason.strip():
        raise ApiError("reason_required")
    service = configured_action_service(request, auth)
    if service is None:
        raise ApiError("service_paused")
    if not auth.consume_reauth(user, body.reauthentication, hardware=hardware):
        raise ApiError("hardware_required" if hardware else "reauthentication_required")
    return service


@router.get("/operations/{operation_no}")
def operation_preview(auth: Auth, user: Staff, operation_no: str, request: Request):
    return workspace.operation_preview(
        auth,
        user,
        operation_no,
        configured_action_service(request, auth),
    )


@router.post("/operations/{operation_no}/undo", dependencies=WRITE)
def undo(
    operation_no: str, body: ConfirmedAction, request: Request, auth: Auth, user: Staff
):
    preview = workspace.operation_preview(auth, user, operation_no)
    if not preview["reversible"]:
        raise ApiError("operation_conflict")
    service = action_service(request, auth, user, body)
    from app.admin.procurement_routes import verify_operator

    try:
        impacts = service.undo(
            Actor("staff", user["id"]),
            reason=body.reason,
            operation_no=operation_no if not preview["batch_no"] else None,
            batch_no=preview["batch_no"],
            authorize_linked=lambda unit, scope: verify_operator(unit, user, scope),
        )
    except ReversalConflict as error:
        raise ApiError("operation_conflict", {"message": str(error)}) from error
    except (LookupError, ValueError, WriteConflict) as error:
        raise ApiError("operation_conflict") from error
    except PermissionError as error:
        raise ApiError("forbidden") from error
    reversal = next(
        (impact for impact in impacts if impact.get("kind") == "shopify_reversal"), None
    )
    return {"undone": True, "sync_status": "pending"} if reversal else {"undone": True}


@router.post("/alerts/{alert_id}/resolve", dependencies=WRITE)
def resolve_alert(
    alert_id: int, body: ConfirmedAction, request: Request, auth: Auth, user: Staff
):
    with auth.connect() as connection:
        if not workspace.allowed(
            user, workspace.permissions(connection, user), "system", write=True
        ):
            raise ApiError("forbidden")
    service = action_service(request, auth, user, body)
    table = service.tables["alerts"]
    with service.transaction(
        Actor("staff", user["id"]), "alert.resolve", reason=body.reason
    ) as unit:
        alert = unit.record(table, alert_id, lock=True)
        if (
            not alert
            or alert["deleted_at"] is not None
            or (alert["type"] in SECURITY_ALERTS and user["level"] != "super_admin")
        ):
            raise ApiError("not_found")
        if alert["status"] == "open":
            unit.change(
                table,
                alert_id,
                alert["version"],
                {"status": "resolved", "handled_by": user["id"]},
            )
    return {"resolved": True}


@router.post("/emergency-stop", dependencies=WRITE)
def emergency_stop(body: ConfirmedAction, request: Request, auth: Auth, user: Staff):
    with auth.connect() as connection:
        if not workspace.can_stop(user, workspace.permissions(connection, user)):
            raise ApiError("forbidden")
    service = action_service(request, auth, user, body)
    try:
        url = celery_broker_url()
    except RuntimeError as error:
        raise ApiError("service_paused") from error
    with Redis.from_url(url, socket_timeout=3, socket_connect_timeout=3) as cache:
        try:
            synced = EmergencyStop(cache, service).activate(
                Actor("staff", user["id"]),
                permitted=True,
                reason=body.reason,
            )
        except PermissionError as error:
            raise ApiError("forbidden") from error
    return {"stopped": True, "cache_synced": synced}
