import logging
import re
import traceback

SENSITIVE_FIELDS = re.compile(
    r"birth|email|phone|address|recipient|random_code|piece_code|fingerprint|secret|token|"
    r"password|payload|result_enc|display_name|subject_name|handle|remark|giver_note|body|contact|"
    r"account$|credential|passkey|payment_url|visitor_code|guest_code|ticket|api_key|private_key|checkout_email|reason$|"
    r"engraving|preferences|details|visibility|content|snapshot|_enc$|_hash$|"
    r"出生|生日|邮箱|电话|地址|随机码",
    re.IGNORECASE,
)
SENSITIVE_TEXT = re.compile(
    r"\b[^\s@]+@[\w.-]+\.[a-z]{2,}\b|"
    r"(?<!\w)\+?\d[\d .()-]{7,}\d|"
    r"\b\d{4}-\d{2}-\d{2}\b|"
    r"https?://[^\s]+|\b(?:Bearer|Basic)\s+[A-Za-z0-9_+/=-]+|"
    r"\b\d+\s+.{1,40}\b(?:street|st|avenue|ave|road|rd|lane|ln|drive|dr)\b",
    re.IGNORECASE,
)
REDACTED = "[redacted]"
INVENTORY_BATCH_KEY = re.compile(
    r"inv-(?:production|adjust|count)-"
    r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
)
SAFE_EVENTS = frozenset(
    {
        "api.unhandled_error",
        "algorithm.pool_timeout",
        "emergency.cache_sync_failed",
        "approval.jobs_unconfigured",
        "approval.job_failed",
        "verification.metrics_failed",
        "trace.rejection_audit_failed",
    }
)
STANDARD_FIELDS = frozenset(logging.makeLogRecord({}).__dict__)
HTTP_METHODS = frozenset(
    {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "CONNECT", "TRACE"}
)


class RedactingFilter(logging.Filter):
    """Protect arbitrary messages, arguments, extras and exception text."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info and record.exc_info[2]:
            frames = traceback.extract_tb(record.exc_info[2])
            record.stack_info = "\n".join(
                f"{frame.name}:{frame.lineno}" for frame in frames
            )
        else:
            record.stack_info = None
        record.exc_info = None
        record.exc_text = None
        if record.name == "uvicorn.access":
            if not isinstance(record.args, tuple) or len(record.args) != 5:
                return False
            _, method, _, version, status = record.args
            record.msg = '%s - "%s %s HTTP/%s" %d'
            record.args = (
                REDACTED,
                method if isinstance(method, str) and method in HTTP_METHODS else "-",
                REDACTED,
                version if version in ("1.0", "1.1", "2", "3") else "-",
                status if isinstance(status, int) and 100 <= status <= 599 else 500,
            )
        else:
            if (
                not isinstance(record.msg, str)
                or record.msg not in SAFE_EVENTS
                or record.args
            ):
                record.msg = REDACTED
            record.args = ()
        for key in record.__dict__.keys() - STANDARD_FIELDS:
            record.__dict__[key] = REDACTED
        return True


def protect_logging() -> None:
    loggers = [
        logging.getLogger(),
        *(
            logger
            for logger in logging.Logger.manager.loggerDict.values()
            if isinstance(logger, logging.Logger)
        ),
    ]
    handlers = {handler for logger in loggers for handler in logger.handlers}
    if logging.lastResort is not None:
        handlers.add(logging.lastResort)
    for handler in handlers:
        if not any(isinstance(item, RedactingFilter) for item in handler.filters):
            handler.addFilter(RedactingFilter())


def audit_value(value, field_name: str = ""):
    if value is None:
        return None
    if SENSITIVE_FIELDS.search(field_name) or isinstance(
        value, (bytes, bytearray, memoryview)
    ):
        return REDACTED
    if isinstance(value, dict):
        return {key: audit_value(item, key) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [audit_value(item, field_name) for item in value]
    if isinstance(value, str):
        # These structured references link saved operations to the inventory outbox.
        if field_name == "batch_key" and INVENTORY_BATCH_KEY.fullmatch(value):
            return value
        if SENSITIVE_TEXT.search(value):
            return REDACTED
    return value
