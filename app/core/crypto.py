import hashlib
import hmac
import json
import os
from dataclasses import dataclass, field
from typing import Protocol
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class MasterKey(Protocol):
    """A managed master key, addressed by the process's service identity."""

    def wrap(self, plaintext: bytes, *, context: bytes) -> bytes: ...

    def unwrap(self, ciphertext: bytes, *, context: bytes) -> bytes: ...


@dataclass(frozen=True)
class WrappedKey:
    key_id: UUID
    purpose: str
    ciphertext: bytes = field(repr=False)

    @property
    def context(self) -> bytes:
        return json.dumps(
            [self.purpose, self.key_id.hex], separators=(",", ":")
        ).encode()

    @classmethod
    def generate(cls, master: MasterKey, key_id: UUID, purpose: str):
        context = cls(key_id, purpose, b"").context
        return cls(key_id, purpose, master.wrap(os.urandom(32), context=context))


class DataKeys(Protocol):
    def active(self, category: str) -> WrappedKey: ...

    def by_id(self, key_id: UUID) -> WrappedKey: ...


class Envelope:
    """Volume 4 §12.2. Key metadata is bound to the same authenticated record."""

    def __init__(self, master: MasterKey, keys: DataKeys):
        self.master = master
        self.keys = keys

    def _cipher(self, key: WrappedKey, category: str) -> AESGCM:
        if key.purpose != f"data:{category}":
            raise ValueError("Unexpected encryption key purpose")
        raw = self.master.unwrap(key.ciphertext, context=key.context)
        if len(raw) != 32:
            raise ValueError("An AES-256 key must have 32 bytes")
        return AESGCM(raw)

    @staticmethod
    def _aad(header: bytes, table: str, column: str, record: int | str) -> bytes:
        return (
            header
            + json.dumps([table, column, str(record)], separators=(",", ":")).encode()
        )

    def encrypt(
        self,
        category: str,
        table: str,
        column: str,
        record: int | str,
        plaintext: bytes,
    ) -> bytes:
        key = self.keys.active(category)
        header = b"\x01" + key.key_id.bytes
        nonce = os.urandom(12)
        ciphertext = self._cipher(key, category).encrypt(
            nonce, plaintext, self._aad(header, table, column, record)
        )
        return header + nonce + ciphertext

    def decrypt(
        self, category: str, table: str, column: str, record: int | str, value: bytes
    ) -> bytes:
        if len(value) < 45 or value[0] != 1:
            raise ValueError("Unsupported ciphertext format")
        header, nonce, ciphertext = value[:17], value[17:29], value[29:]
        key = self.keys.by_id(UUID(bytes=header[1:]))
        return self._cipher(key, category).decrypt(
            nonce, ciphertext, self._aad(header, table, column, record)
        )


class KeyedHasher:
    def __init__(self, master: MasterKey, key: WrappedKey):
        if key.purpose != "hash":
            raise ValueError("A separately generated hash key is required")
        self.master = master
        self.key = key

    def digest(self, field_name: str, normalized_value: bytes) -> bytes:
        raw = self.master.unwrap(self.key.ciphertext, context=self.key.context)
        if len(raw) != 32:
            raise ValueError("A hash key must have 32 bytes")
        prefix = json.dumps(field_name, separators=(",", ":")).encode() + b"\0"
        return hmac.digest(raw, prefix + normalized_value, hashlib.sha256)
