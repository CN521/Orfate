import base64
import binascii
import re
from datetime import timedelta
from uuid import UUID

from cryptography.exceptions import InvalidTag

from app.core.errors import ApiError
from app.outreach.config import preference_origin

TOKEN = re.compile(r"[A-Za-z0-9_-]{80,512}")
CONTEXT = "email-preferences-v1"


def manage_link(crypto, owner, generation, now):
    payload = [owner, str(generation), int((now + timedelta(days=30)).timestamp())]
    encrypted = crypto.encrypt(
        "outreach", "outreach_contacts", "email_link", CONTEXT, payload
    )
    token = base64.urlsafe_b64encode(encrypted).decode().rstrip("=")
    return preference_origin() + "/pages/email-preferences#token=" + token


def from_link(crypto, token, now):
    try:
        if not TOKEN.fullmatch(token):
            raise ValueError
        encrypted = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        owner, generation, valid_until = crypto.decrypt(
            "outreach", "outreach_contacts", "email_link", CONTEXT, encrypted
        )
        if (
            type(owner) is not int
            or type(valid_until) is not int
            or now.timestamp() >= valid_until
        ):
            raise ValueError
        return owner, UUID(generation)
    except (ValueError, InvalidTag, KeyError, TypeError, binascii.Error) as error:
        raise ApiError("email_preferences_link_invalid") from error


def lock_contact(db, owner, generation):
    customer = db.execute(
        """
        SELECT id FROM customers WHERE id=%s AND status='active' AND deleted_at IS NULL
        FOR UPDATE
        """,
        (owner,),
    ).fetchone()
    if (
        not customer
        or not db.execute(
            "SELECT 1 FROM outreach_contacts WHERE customer_id=%s AND generation=%s",
            (owner, generation),
        ).fetchone()
    ):
        raise ApiError("email_preferences_link_invalid")
