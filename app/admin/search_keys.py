import hmac
import re

from app.core.crypto import KeyedHasher
from app.core.random_codes import POSITIONS, format_code, normalize_code, valid_code

EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
PHONE = re.compile(r"\+[1-9][0-9]{6,14}")


def classify(term):
    if EMAIL.fullmatch(term):
        return "email", term.casefold()
    phone = re.sub(r"[\s().-]", "", term)
    if PHONE.fullmatch(phone):
        return "phone", phone
    normalized = normalize_code(term)
    if len(normalized) != 12 or any(
        character not in POSITIONS for character in normalized
    ):
        return None, term
    if not valid_code(normalized, 12):
        if re.fullmatch(r"[A-Za-z0-9]{4}(?:[ -][A-Za-z0-9]{4}){2}", term):
            return "invalid_piece_code", None
        return None, term
    return "piece_code", format_code(normalized)


class LookupKeys:
    def __init__(self, master, wrapped):
        self.master = master
        self.wrapped = wrapped
        self.contacts = KeyedHasher(master, wrapped)

    def digest(self, kind, normalized):
        value = normalized.encode()
        if kind == "piece_code":
            # The card identifier uses the direct HMAC specified by Volume 4 §9.1.
            raw = self.master.unwrap(
                self.wrapped.ciphertext, context=self.wrapped.context
            )
            if len(raw) != 32:
                raise ValueError("A hash key must have 32 bytes")
            return hmac.digest(raw, value, "sha256")
        return self.contacts.digest(kind, value)
