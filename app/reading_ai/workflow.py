import asyncio
import os
from datetime import UTC, datetime
from functools import lru_cache
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from app.core.errors import ApiError
from app.core.reading_crypto import configured_crypto
from app.reading_ai.inputs import fallback_copy, normalize_lang, reading_inputs
from app.reading_ai.provider import FixtureProvider, OpenAIProvider

DEADLINE_SECONDS = 30
MAX_BODY = 8000
TASK_NAME = "app.tasks.interpret_reading"
IN_PROGRESS = ("queued", "writing")
LIVE_PROVIDERS = ("fixture", "openai")


def enabled():
    return os.environ.get("ORFATE_LOCAL_AI_ENABLED") == "true"


def timeout_seconds():
    raw = os.environ.get("ORFATE_AI_TIMEOUT_SECONDS", str(DEADLINE_SECONDS))
    try:
        value = int(raw)
    except ValueError:
        return DEADLINE_SECONDS
    return value if 0 < value <= 300 else DEADLINE_SECONDS


def current_version(connection):
    return connection.execute("""
        SELECT id,provider,model,fallback_copy FROM ai_copy_versions WHERE active
    """).fetchone()


def prepare(
    connection, crypto, row, result, *, for_self=True, historical=False, lang="en"
):
    target_lang = normalize_lang(lang)
    copy = current_version(connection)
    if copy is None:
        raise ApiError("service_paused")
    fallback = fallback_copy(copy["fallback_copy"], result, lang=target_lang)
    runnable = enabled() and not historical and copy["provider"] in LIVE_PROVIDERS
    payload = None
    if runnable:
        payload = crypto.encrypt(
            "reading",
            "reading_texts",
            "inputs_enc",
            row["public_id"],
            reading_inputs(result, for_self=for_self, lang=target_lang),
        )
    connection.execute(
        """
        INSERT INTO reading_texts (
            reading_id,lang,status,body,model,prompt_version,copy_version_id,inputs_enc,
            fallback_body,deadline_at,generated_at
        ) VALUES (
            %s,%s,%s,%s,%s,%s,%s,%s,%s,
            CASE WHEN %s THEN clock_timestamp() + %s * interval '1 second' END,
            CASE WHEN NOT %s THEN clock_timestamp() END
        )
        ON CONFLICT (reading_id,lang) DO NOTHING
    """,
        (
            row["id"],
            target_lang,
            "queued" if runnable else "fallback",
            "" if runnable else fallback,
            copy["model"],
            str(copy["id"]),
            copy["id"],
            payload,
            fallback,
            runnable,
            timeout_seconds(),
            runnable,
        ),
    )
    return runnable


def expire(connection, reading_id=None):
    filters = "" if reading_id is None else " AND reading_id=%s"
    connection.execute(
        """
        UPDATE reading_texts SET status='fallback',body=fallback_body,generation=generation+1,
            updated_at=clock_timestamp(),generated_at=clock_timestamp(),version=version+1
        WHERE status IN ('queued','writing') AND deadline_at<=clock_timestamp()
    """
        + filters,
        () if reading_id is None else (reading_id,),
    )


def text_view(connection, crypto, row, after, generation, *, lang="en"):
    target_lang = normalize_lang(lang)
    reading_id = row["id"]
    query = """
        SELECT body,status,generation,deadline_at <= clock_timestamp() AS expired
        FROM reading_texts WHERE reading_id=%s AND lang=%s
    """
    saved = connection.execute(query, (reading_id, target_lang)).fetchone()
    should_kick = False
    if saved is None or saved["body"] is None and saved["status"] not in IN_PROGRESS:
        result = crypto.decrypt(
            "reading", "readings", "result_enc", row["public_id"], row["result_enc"]
        )
        if saved is None:
            has_other_lang = bool(
                connection.execute(
                    "SELECT 1 FROM reading_texts WHERE reading_id=%s LIMIT 1",
                    (reading_id,),
                ).fetchone()
            )
            on_demand = enabled() and (target_lang != "en" or has_other_lang)
            should_kick = prepare(
                connection,
                crypto,
                row,
                result,
                historical=not on_demand,
                lang=target_lang,
            )
            saved = connection.execute(query, (reading_id, target_lang)).fetchone()
        if saved["body"] is None:
            copy = current_version(connection)
            body = fallback_copy(copy["fallback_copy"], result, lang=target_lang)
            return {
                "text": body,
                "status": "fallback",
                "reset": True,
                "next_after": len(body),
                "generation": saved["generation"],
            }
    if saved["status"] in IN_PROGRESS and saved["expired"]:
        expire(connection, reading_id)
        saved = connection.execute(query, (reading_id, target_lang)).fetchone()
    body = saved["body"] or ""
    reset = (
        generation is not None and generation != saved["generation"]
    ) or after > len(body)
    view = {
        "text": body[0 if reset else after :],
        "status": "writing" if saved["status"] in IN_PROGRESS else saved["status"],
        "reset": reset,
        "next_after": len(body),
        "generation": saved["generation"],
    }
    if should_kick:
        connection.commit()
        kick()
    return view


@lru_cache(maxsize=2)
def publisher(url):
    from celery import Celery

    client = Celery("orfate-reading", broker=url)
    client.conf.broker_connection_timeout = 1
    client.conf.broker_transport_options = {
        "socket_connect_timeout": 1,
        "socket_timeout": 1,
    }
    return client


def kick():
    url = os.environ.get("ORFATE_CELERY_BROKER_URL")
    if not enabled() or not url:
        return
    from kombu.exceptions import OperationalError

    try:
        publisher(url).send_task(TASK_NAME, retry=False, ignore_result=True)
    except (OperationalError, OSError):
        # The committed job remains available to the periodic worker drain.
        pass


def connect_worker():
    url = os.environ["ORFATE_WORKER_DATABASE_URL"].replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=5)


def claim_job(connect):
    with connect() as connection:
        expire(connection)
        connection.execute(
            """
            UPDATE ai_call_logs SET outcome='timeout',
                elapsed_ms=greatest(0, (extract(epoch FROM deadline_at-started_at)*1000)::integer)
            WHERE outcome='writing' AND deadline_at <= clock_timestamp()
        """
        )
        row = connection.execute("""
            SELECT t.id,t.copy_version_id,t.inputs_enc,t.deadline_at,r.public_id,
                   v.model,v.provider,v.prompt
            FROM reading_texts t
            JOIN readings r ON r.id=t.reading_id
            JOIN ai_copy_versions v ON v.id=t.copy_version_id
            WHERE t.status='queued' AND t.deadline_at > clock_timestamp()
            ORDER BY t.deadline_at, t.id LIMIT 1 FOR UPDATE OF t SKIP LOCKED
        """).fetchone()
        if row is not None:
            row["job_token"] = uuid4()
            connection.execute(
                "UPDATE reading_texts SET status='writing',job_token=%s WHERE id=%s",
                (row["job_token"], row["id"]),
            )
    return row


def create_provider(row):
    if row["provider"] == "fixture":
        return FixtureProvider(row["model"], row["prompt"])
    if row["provider"] == "openai":
        return OpenAIProvider(row["model"], row["prompt"])
    raise ValueError("No interpretation provider is configured")


async def write_stream(connect, row, provider, inputs):
    # This timeout also applies while waiting for the first chunk.
    timeout = max(0.0, (row["deadline_at"] - datetime.now(UTC)).total_seconds())
    received = 0
    async with asyncio.timeout(timeout):
        async for part in provider.generate("reading", inputs, stream=True):
            if not isinstance(part, str) or "\x00" in part:
                raise ValueError("Invalid interpretation chunk")
            received += len(part)
            if received > MAX_BODY:
                raise ValueError("Interpretation is too long")
            if not part:
                continue
            with connect() as connection:
                updated = connection.execute(
                    """
                    UPDATE reading_texts SET body=body || %s,updated_at=clock_timestamp()
                    WHERE id=%s AND job_token=%s AND status='writing' AND deadline_at>clock_timestamp()
                """,
                    (part, row["id"], row["job_token"]),
                ).rowcount
                if updated != 1:
                    raise TimeoutError
    if not received:
        raise ValueError("Empty interpretation")


def finish(connect, row, outcome):
    with connect() as connection:
        if outcome == "ready":
            finished = connection.execute(
                """
                UPDATE reading_texts SET status='ready',inputs_enc=NULL,
                    updated_at=clock_timestamp(),generated_at=clock_timestamp(),version=version+1
                WHERE id=%s AND job_token=%s AND status='writing' AND deadline_at>clock_timestamp()
            """,
                (row["id"], row["job_token"]),
            ).rowcount
            if not finished:
                outcome = "timeout"
        if outcome != "ready":
            connection.execute(
                """
                UPDATE reading_texts SET status='fallback',body=fallback_body,generation=generation+1,
                    updated_at=clock_timestamp(),generated_at=clock_timestamp(),version=version+1
                WHERE id=%s AND job_token=%s AND status='writing'
            """,
                (row["id"], row["job_token"]),
            )
        connection.execute(
            """
            UPDATE ai_call_logs SET outcome=%s,
                elapsed_ms=greatest(0, least(2147483647,
                    (extract(epoch FROM clock_timestamp()-started_at)*1000)::bigint))::integer
            WHERE id=%s
        """,
            (outcome, row["job_token"]),
        )


def run_one(
    connect=connect_worker,
    crypto_loader=configured_crypto,
    provider_factory=create_provider,
):
    row = claim_job(connect)
    if row is None:
        return False
    try:
        crypto = crypto_loader()
        inputs = crypto.decrypt(
            "reading",
            "reading_texts",
            "inputs_enc",
            row["public_id"],
            row["inputs_enc"],
        )
        provider = provider_factory(row)
        with connect() as connection:
            connection.execute(
                """
                INSERT INTO ai_call_logs (id,purpose,provider,model,copy_version_id,input_fields,deadline_at,outcome)
                VALUES (%s,'reading',%s,%s,%s,%s,%s,'writing')
            """,
                (
                    row["job_token"],
                    row["provider"],
                    row["model"],
                    row["copy_version_id"],
                    sorted(inputs),
                    row["deadline_at"],
                ),
            )
        asyncio.run(write_stream(connect, row, provider, inputs))
        outcome = "ready"
    except TimeoutError:
        outcome = "timeout"
    except Exception:  # noqa: BLE001 - provider errors must fall back without logging their text.
        outcome = "failed"
    finish(connect, row, outcome)
    return True
