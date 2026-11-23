from collections.abc import Mapping

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

ERRORS = {
    "login_required": (401, "Sign in is required."),
    "email_preferences_link_invalid": (
        403,
        "This email preference link is invalid or has expired.",
    ),
    "profile_incomplete": (403, "Complete your account profile."),
    "forbidden": (403, "Access is not allowed."),
    "not_found": (404, "The requested resource was not found."),
    "validation_failed": (422, "Some fields are invalid."),
    "time_unknown": (422, "Birth time is unknown."),
    "time_precision_invalid": (422, "Time precision is invalid."),
    "hour_invalid": (422, "The hour is invalid."),
    "minute_invalid": (422, "The minute is invalid."),
    "longitude_range_invalid": (422, "The longitude range is invalid."),
    "longitude_span_too_wide": (422, "The longitude range is too wide."),
    "gender_invalid": (422, "Gender is invalid."),
    "place_unresolved": (422, "The location could not be resolved."),
    "profile_limit_reached": (409, "The profile limit has been reached."),
    "address_limit_reached": (409, "The address limit has been reached."),
    "cart_token_invalid": (409, "Your guest shopping bag session has ended."),
    "group_name_taken": (409, "A group with this name already exists."),
    "duplicate_profile": (409, "A matching profile already exists."),
    "profile_replace_confirmation_required": (
        409,
        "Confirm the replacement of your saved profile.",
    ),
    "recalc_limit_reached": (409, "The recalculation limit has been reached."),
    "profile_linked": (409, "A linked profile cannot be recalculated."),
    "name_change_limit": (409, "The name change limit has been reached."),
    "handle_taken": (409, "The handle is unavailable."),
    "out_of_stock": (409, "Some items are out of stock."),
    "addon_rule_violation": (422, "Add-on requirements were not met."),
    "recipients_not_confirmed": (422, "Confirm the recipients."),
    "order_not_cancellable": (409, "This order cannot be cancelled online."),
    "order_lookup_failed": (404, "We couldn’t find an order with those details."),
    "cancel_fee_required": (409, "A cancellation fee must be confirmed."),
    "custom_unavailable": (409, "Custom design is unavailable."),
    "revision_limit_reached": (409, "The revision limit has been reached."),
    "quote_expired": (409, "The quote has expired."),
    "quote_changed": (409, "The bag or price has changed. Review a new quote."),
    "cart_empty": (409, "The shopping bag is empty."),
    "checkout_line_limit": (409, "The order contains too many pieces."),
    "recipient_unavailable": (409, "Update the recipient before checkout."),
    "payment_link_expired": (409, "The payment window has ended."),
    "packing_order_unavailable": (409, "The order is unavailable for packing."),
    "packing_piece_mismatch": (409, "The piece does not match this shipment."),
    "packing_piece_unavailable": (409, "The piece is unavailable for this shipment."),
    "packing_photo_required": (409, "Upload a photograph of the piece before packing."),
    "packing_card_invalid": (422, "Check the card code."),
    "packing_card_unissued": (409, "The card was not issued here."),
    "packing_card_used": (409, "The card was already used."),
    "packing_incomplete": (
        409,
        "Verify and bind a card to each piece before dispatch.",
    ),
    "already_held": (409, "This piece already has a registered owner."),
    "aftersale_evidence_invalid": (
        422,
        "Check the size and format of the attachments.",
    ),
    "aftersale_unavailable": (409, "This after-sales request is unavailable."),
    "aftersale_window_closed": (409, "The after-sales request window has ended."),
    "aftersale_photo_required": (422, "Attach a photo of the shipping issue."),
    "aftersale_duplicate": (409, "An after-sales case already covers this piece."),
    "aftersale_material_unavailable": (409, "Select an available material batch."),
    "aftersale_second_review": (
        409,
        "Another authorized operator must confirm the refund.",
    ),
    "aftersale_transition_invalid": (
        409,
        "This action is unavailable at the current stage.",
    ),
    "aftersale_disposition_invalid": (
        422,
        "Check the inspection and recovery details.",
    ),
    "aftersale_replacement_pending": (409, "Dispatch the replacement order first."),
    "verify_failed": (
        404,
        "We couldn’t verify the piece. Check the number and card code.",
    ),
    "rate_limited": (429, "Try again later."),
    "idempotency_conflict": (409, "This request key was used for a different request."),
    "service_paused": (503, "This service is temporarily paused."),
    "engine_input_invalid": (500, "The calculation could not be completed."),
    "engine_timeout": (503, "The calculation is temporarily unavailable."),
    "internal_error": (500, "An unexpected error occurred."),
    "reason_required": (422, "A reason is required."),
    "reauthentication_required": (403, "Verify your identity again."),
    "hardware_required": (403, "An attested hardware security key is required."),
    "operation_conflict": (409, "The operation can no longer be undone."),
    "app_proxy_signature_invalid": (403, "The proxy signature could not be verified."),
    "app_proxy_timestamp_expired": (
        403,
        "The proxy request timestamp is outside the allowed window.",
    ),
    "webhook_signature_invalid": (401, "The webhook signature could not be verified."),
}


class ApiError(Exception):
    def __init__(self, code: str, details: dict | None = None):
        self.code = code
        self.details = details or {}
        super().__init__(ERRORS[code][1])


def error_response(
    request: Request,
    error: ApiError,
    *,
    status: int | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    default_status, message = ERRORS[error.code]
    safe_headers = dict(headers or {})
    if "v1" in request.url.path.split("/"):
        safe_headers["X-Orfate-Api-Version"] = "1"
    return JSONResponse(
        {"error": {"code": error.code, "message": message, "details": error.details}},
        status_code=status or default_status,
        headers=safe_headers,
    )


async def http_error(request: Request, error: HTTPException):
    codes = {
        401: "login_required",
        403: "forbidden",
        404: "not_found",
        429: "rate_limited",
        503: "service_paused",
    }
    fallback = "internal_error" if error.status_code >= 500 else "validation_failed"
    return error_response(
        request,
        ApiError(codes.get(error.status_code, fallback)),
        status=error.status_code,
        headers=error.headers,
    )


async def invalid_request(request: Request, error: RequestValidationError):
    fields = {
        location[1]
        for item in error.errors()
        if item["type"] not in {"extra_forbidden", "json_invalid"}
        and len(location := item["loc"]) > 1
        and isinstance(location[1], str)
        and location[1].isidentifier()
    }
    return error_response(
        request, ApiError("validation_failed", {"fields": sorted(fields)})
    )
