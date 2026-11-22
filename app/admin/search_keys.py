import hmac
import re

from app.core.crypto import KeyedHasher

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
POSITIONS = {character: index for index, character in enumerate(ALPHABET)}
CORRECTIONS = str.maketrans("ILOU", "110V")
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
PHONE = re.compile(r"\+[1-9][0-9]{6,14}")


def classify(term):
    if EMAIL.fullmatch(term):
        return "email", term.casefold()
    phone = re.sub(r"[\s().-]", "", term)
    if PHONE.fullmatch(phone):
        return "phone", phone
    normalized = re.sub(r"[\s-]", "", term).upper().translate(CORRECTIONS)
    if len(normalized) != 12 or any(
        character not in POSITIONS for character in normalized
    ):
        return None, term
    total = 0
    for index, character in enumerate(reversed(normalized[:-1])):
        high, low = divmod(POSITIONS[character] * (2 - index % 2), 32)
        total += high + low
    if ALPHABET[-total % 32] != normalized[-1]:
        if re.fullmatch(r"[A-Za-z0-9]{4}(?:[ -][A-Za-z0-9]{4}){2}", term):
            return "invalid_piece_code", None
        return None, term
    return "piece_code", "-".join(
        normalized[index : index + 4] for index in range(0, 12, 4)
    )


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
