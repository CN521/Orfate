import re
from datetime import datetime

LIMIT = 20
PUBLIC_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", re.ASCII)


def result(check, status, **details):
    return {"check": check, "status": status, **details}


def measured(check, count, **details):
    return result(check, "fail" if count else "pass", issues=count, **details)


def identifiers(values):
    return sorted(
        {
            value
            for value in values
            if isinstance(value, str) and PUBLIC_CODE.fullmatch(value)
        }
    )[:LIMIT]


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo is not None else None
    except ValueError:
        return None
