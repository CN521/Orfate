"""Append-only trace events. Callers supply internal object and document identifiers."""

import hashlib
import hmac
import ipaddress
import re
from contextvars import ContextVar
from uuid import uuid4

from psycopg.rows import tuple_row

request_trace = ContextVar("request_trace", default=None)
REFERENCE = re.compile(r"[a-zA-Z0-9_-]{1,128}")


def digest(key, label, value):
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("Trace digest key unavailable")
    return hmac.digest(key, b"orfate:trace-" + label.encode() + b"\0" + value, "sha256")


def authenticate_context(
    staff_id, key, token_hash, device=None, address=None, credential=None
):
    context = request_trace.get()
    if context is None:
        return
    network = None
    if address:
        try:
            ip = ipaddress.ip_address(address)
            network = str(
                ipaddress.ip_network((ip, 24 if ip.version == 4 else 64), strict=False)
            )
        except ValueError:
            pass
    context.update(
        actor_id=staff_id,
        session_hash=digest(key, "session", bytes(token_hash)),
        network_hash=digest(key, "network", network.encode()) if network else None,
        device_hash=digest(key, "device", hashlib.sha256(device.encode()).digest())
        if device and len(device) == 43
        else None,
        credential_hash=digest(key, "credential", credential) if credential else None,
    )


def raw_connection(connection):
    # SQLAlchemy uses the same psycopg connection and transaction.
    return getattr(
        getattr(connection, "connection", None), "driver_connection", connection
    )


def append_event(
    connection,
    actor_type,
    actor_id,
    action,
    *,
    result="applied",
    source=None,
    operation_no=None,
    batch_no=None,
    objects=(),
    documents=(),
    references=(),
    result_code=None,
    reason_code=None,
    deduplicate=False,
):
    action = action.replace("-", "_")
    context = request_trace.get() or {}
    captured = (
        actor_type == "staff"
        and actor_id is not None
        and actor_id == context.get("actor_id")
    )
    source = source or ("admin_user" if captured else "system")
    if actor_type not in {"staff", "customer", "system", "external", "unknown"}:
        actor_type, actor_id = "unknown", None
    # Internal references can be UUIDs or numeric identifiers. Never accept free text.
    for ref in (operation_no, batch_no):
        if ref is not None and not REFERENCE.fullmatch(str(ref)):
            raise ValueError("Invalid trace internal reference")
    with raw_connection(connection).cursor(row_factory=tuple_row) as cursor:
        if deduplicate:
            # Serialize per fixed action/result/actor; at most one event per minute.
            key = f"trace:{action}:{result}:{actor_id or 0}"
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (key,)
            )
            cursor.execute(
                """SELECT 1 FROM admin_trace_events
                WHERE action=%s AND result=%s AND actor_id IS NOT DISTINCT FROM %s
                AND occurred_at > now()-interval '1 minute' LIMIT 1""",
                (action, result, actor_id),
            )
            if cursor.fetchone():
                return None
        cursor.execute(
            """INSERT INTO trace_events
            (event_no,request_no,actor_type,actor_id,action,result,source,operation_no,batch_no,
            result_code,reason_code,device_context_status,session_hash,network_hash,device_hash,credential_hash)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
            (
                uuid4(),
                context.get("request_no"),
                actor_type,
                actor_id,
                action,
                result,
                source,
                operation_no,
                batch_no,
                result_code,
                reason_code,
                "captured"
                if captured
                else "unavailable"
                if actor_type in {"staff", "unknown"}
                else "not_applicable",
                *(
                    context.get(name) if captured else None
                    for name in (
                        "session_hash",
                        "network_hash",
                        "device_hash",
                        "credential_hash",
                    )
                ),
            ),
        )
        event_id = cursor.fetchone()[0]
        for table, record_id, field, history_id in objects:
            if not REFERENCE.fullmatch(str(record_id)):
                raise ValueError("Invalid trace object identifier")
            cursor.execute(
                """INSERT INTO trace_event_objects(event_id,object_type,object_id,relation,field_name,change_history_id)
                VALUES (%s,%s,%s,'direct',%s,%s) ON CONFLICT DO NOTHING""",
                (event_id, table, str(record_id), field, history_id),
            )
        for table, record_id in references:
            if not REFERENCE.fullmatch(str(record_id)):
                raise ValueError("Invalid trace reference identifier")
            cursor.execute(
                """INSERT INTO trace_event_objects(event_id,object_type,object_id,relation)
                VALUES (%s,%s,%s,'reference') ON CONFLICT DO NOTHING""",
                (event_id, table, str(record_id)),
            )
        document_links = list(documents)
        if operation_no:
            document_links.append(("operation", operation_no))
        if batch_no:
            document_links.append(("batch", batch_no))
        for kind, ref in document_links:
            if not REFERENCE.fullmatch(str(ref)):
                raise ValueError("Invalid trace document identifier")
            cursor.execute(
                """INSERT INTO trace_event_documents(event_id,document_type,document_ref)
                VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",
                (event_id, kind, str(ref)),
            )
        return event_id
