import base64
import hmac
import json
import os
from functools import lru_cache
from uuid import NAMESPACE_URL, uuid5

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.crypto import Envelope, KeyedHasher, WrappedKey
from app.core.errors import ApiError


class LocalMaster:
    def __init__(self, key):
        self.cipher = AESGCM(hmac.digest(key, b"orfate-reading-master-v1", "sha256"))

    def wrap(self, plaintext, *, context):
        nonce = os.urandom(12)
        return nonce + self.cipher.encrypt(nonce, plaintext, context)

    def unwrap(self, ciphertext, *, context):
        return self.cipher.decrypt(ciphertext[:12], ciphertext[12:], context)


class LocalReadingKeys:
    def __init__(self, master, root):
        self.keys = {}
        for purpose in (
            "data:birth",
            "data:reading",
            "data:receipt",
            "data:address",
            "data:checkout",
            "data:piece_card",
            "data:holding",
            "data:aftersale",
            "data:outreach",
            "hash",
        ):
            key_id = uuid5(NAMESPACE_URL, f"urn:orfate:local-reading:v1:{purpose}")
            key = WrappedKey(key_id, purpose, b"")
            raw = hmac.digest(root, purpose.encode(), "sha256")
            self.keys[key_id] = WrappedKey(
                key_id, purpose, master.wrap(raw, context=key.context)
            )

    def by_id(self, key_id):
        return self.keys[key_id]

    def active(self, category):
        return next(
            key for key in self.keys.values() if key.purpose == f"data:{category}"
        )


class ReadingCrypto:
    def __init__(self, envelope, hasher):
        self.envelope = envelope
        self.hasher = hasher

    def digest(self, field, value):
        return self.hasher.digest(field, self.encode(value))

    def encrypt(self, category, table, column, record, value):
        return self.envelope.encrypt(
            category, table, column, record, self.encode(value)
        )

    def decrypt(self, category, table, column, record, value):
        return json.loads(self.envelope.decrypt(category, table, column, record, value))

    @staticmethod
    def encode(value):
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()


@lru_cache(maxsize=1)
def local_crypto(root):
    master = LocalMaster(root)
    keys = LocalReadingKeys(master, root)
    hash_key = next(key for key in keys.keys.values() if key.purpose == "hash")
    return ReadingCrypto(Envelope(master, keys), KeyedHasher(master, hash_key))


def configured_crypto():
    try:
        root = base64.b64decode(os.environ["ORFATE_LOCAL_READING_KEY"], validate=True)
        if len(root) != 32:
            raise ValueError
    except (KeyError, ValueError) as error:
        raise ApiError("service_paused") from error
    return local_crypto(root)
