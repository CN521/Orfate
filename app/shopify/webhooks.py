import os
from collections.abc import Callable
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import MetaData, Table, create_engine, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine

from app.core.errors import ApiError

TASK_NAME = "app.tasks.shopify_webhook"


class WebhookInbox:
    """Durable delivery metadata. Every publish and consumption is guarded by the inbox row."""

    def __init__(self, engine: Engine):
        self.engine = engine
        self.events = Table("webhook_events", MetaData(), autoload_with=engine)

    def accept(
        self,
        delivery_id: str,
        topic: str,
        publish: Callable[[str], None],
        *,
        source_event_id=None,
        resource_gid=None,
    ) -> None:
        events = self.events
        with self.engine.begin() as connection:
            connection.execute(
                insert(events)
                .inline()
                .values(
                    event_id=delivery_id,
                    topic=topic,
                    received_at=datetime.now(UTC),
                    status="pending",
                    source_event_id=source_event_id,
                    resource_gid=resource_gid,
                )
                .on_conflict_do_nothing()
            )
        with self.engine.begin() as connection:
            match = events.c.event_id == delivery_id
            if source_event_id:
                match = or_(
                    match,
                    (events.c.source_event_id == source_event_id)
                    & (events.c.topic == topic),
                )
            query = select(
                events.c.event_id,
                events.c.status,
                events.c.topic,
                events.c.resource_gid,
            ).where(match)
            canonical, status, stored_topic, stored_resource = connection.execute(
                query.with_for_update()
            ).one()
            if stored_topic != topic or stored_resource != resource_gid:
                raise ApiError("validation_failed")
            if status != "pending":
                return
            publish(canonical)
            connection.execute(
                update(events)
                .where(events.c.event_id == canonical)
                .values(
                    status="queued",
                    updated_at=datetime.now(UTC),
                    version=events.c.version + 1,
                )
            )

    def process(self, delivery_id: str, handler=None) -> None:
        events = self.events
        with self.engine.begin() as connection:
            row = connection.execute(
                select(events.c.status, events.c.topic, events.c.resource_gid)
                .where(events.c.event_id == delivery_id)
                .with_for_update()
            ).one_or_none()
            if row is None or row.status in {"processed", "deferred", "failed"}:
                return
            outcome = (
                handler(connection, row.topic, row.resource_gid)
                if handler
                else "processed"
            )
            connection.execute(
                update(events)
                .where(events.c.event_id == delivery_id)
                .values(
                    status=outcome,
                    updated_at=datetime.now(UTC),
                    version=events.c.version + 1,
                )
            )


@lru_cache(maxsize=2)
def _inbox(url: str) -> WebhookInbox:
    return WebhookInbox(create_engine(url, hide_parameters=True, pool_pre_ping=True))


def webhook_inbox(*, worker: bool = False) -> WebhookInbox:
    variable = (
        "ORFATE_WORKER_DATABASE_URL" if worker else "ORFATE_STOREFRONT_DATABASE_URL"
    )
    url = os.environ.get(variable)
    if not url:
        raise ApiError("service_paused")
    return _inbox(url)
