import hmac
import re
import secrets

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
POSITIONS = {character: index for index, character in enumerate(ALPHABET)}
CORRECTIONS = str.maketrans("ILOU", "110V")


def check_character(payload):
    total = 0
    for index, character in enumerate(reversed(payload)):
        high, low = divmod(POSITIONS[character] * (2 - index % 2), 32)
        total += high + low
    return ALPHABET[-total % 32]


def format_code(code):
    return "-".join(code[i : i + 4] for i in range(0, len(code), 4))


def normalize_code(value):
    return re.sub(r"[\s-]", "", value).upper().translate(CORRECTIONS)


def valid_code(code, length):
    return (
        len(code) == length
        and all(character in POSITIONS for character in code)
        and check_character(code[:-1]) == code[-1]
    )


def generate_code(length):
    payload = "".join(secrets.choice(ALPHABET) for _ in range(length - 1))
    return payload + check_character(payload)


def piece_code_hash(key, formatted):
    if len(key) != 32:
        raise ValueError("A hash key must have 32 bytes")
    return hmac.digest(key, formatted.encode(), "sha256")
