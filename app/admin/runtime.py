import base64
import json
import os
from functools import cache
from uuid import UUID

import boto3
from botocore.config import Config
from psycopg.conninfo import conninfo_to_dict
from sqlalchemy import create_engine, inspect

from app.admin.search_keys import LookupKeys
from app.core.crypto import Envelope, WrappedKey
from app.core.errors import ApiError
from app.core.service import ServiceLayer


class KmsMaster:
    def __init__(self, key_arn):
        self.key_arn = key_arn
        self.client = boto3.client(
            "kms",
            config=Config(
                connect_timeout=3, read_timeout=4, retries={"total_max_attempts": 2}
            ),
        )

    def wrap(self, plaintext, *, context):
        return self.client.encrypt(
            KeyId=self.key_arn,
            Plaintext=plaintext,
            EncryptionContext={"orfate": context.decode("utf-8")},
        )["CiphertextBlob"]

    def unwrap(self, ciphertext, *, context):
        return self.client.decrypt(
            KeyId=self.key_arn,
            CiphertextBlob=ciphertext,
            EncryptionContext={"orfate": context.decode("utf-8")},
        )["Plaintext"]


class RuntimeKeys:
    def __init__(self, categories):
        self.current = {}
        self.keys = {}
        for category, configuration in categories.items():
            active_id = UUID(configuration["active"])
            entries = {
                UUID(key_id): WrappedKey(
                    UUID(key_id),
                    f"data:{category}",
                    base64.b64decode(wrapped, validate=True),
                )
                for key_id, wrapped in configuration["keys"].items()
            }
            if active_id not in entries or self.keys.keys() & entries.keys():
                raise ValueError("Invalid runtime data key registry")
            self.current[category] = active_id
            self.keys.update(entries)

    def active(self, category):
        return self.by_id(self.current[category])

    def by_id(self, key_id):
        return self.keys[key_id]


@cache
def configured_lookup():
    arn = os.environ.get("ORFATE_ADMIN_DATA_KEY_ARN")
    if not arn:
        raise ApiError("service_paused")
    try:
        key = json.loads(os.environ["ORFATE_ADMIN_LOOKUP_KEY"])
        return LookupKeys(
            KmsMaster(arn),
            WrappedKey(
                UUID(key["id"]),
                "hash",
                base64.b64decode(key["ciphertext"], validate=True),
            ),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise ApiError("service_paused") from error


@cache
def database_engine(database_url):
    return create_engine(
        "postgresql+psycopg://",
        connect_args=conninfo_to_dict(
            "postgresql://" + database_url.removeprefix("postgresql+psycopg://")
            if database_url.startswith("postgresql+psycopg://")
            else database_url,
            connect_timeout=5,
        ),
        pool_pre_ping=True,
    )


@cache
def configured_service(database_url, names=None):
    if not os.environ.get("ORFATE_ADMIN_DATA_KEY_ARN"):
        return None
    try:
        categories = {"snapshot": json.loads(os.environ["ORFATE_ADMIN_SNAPSHOT_KEYS"])}
        if supplier_keys := os.environ.get("ORFATE_ADMIN_SUPPLIER_KEYS"):
            categories["supplier_contact"] = json.loads(supplier_keys)
        keys = RuntimeKeys(categories)
        cipher = Envelope(KmsMaster(os.environ["ORFATE_ADMIN_DATA_KEY_ARN"]), keys)
    except (KeyError, TypeError, ValueError) as error:
        raise ApiError("service_paused") from error
    engine = database_engine(database_url)
    try:
        names = names or {
            name
            for name in inspect(engine).get_table_names()
            if not name.startswith("admin_") and name != "alembic_version"
        }
        return ServiceLayer.from_database(engine, cipher, names)
    except Exception:
        engine.dispose()
        raise


def action_service(request, auth):
    return getattr(request.app.state, "admin_service", None) or configured_service(
        auth.config.database_url
    )
