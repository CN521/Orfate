import os
from collections.abc import Callable
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import MetaData, Table, create_engine, select, update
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
        self, delivery_id: str, topic: str, publish: Callable[[str], None]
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
                )
                .on_conflict_do_nothing(index_elements=[events.c.event_id])
            )
        with self.engine.begin() as connection:
            query = select(events.c.status, events.c.topic).where(
                events.c.event_id == delivery_id
            )
            status, stored_topic = connection.execute(query.with_for_update()).one()
            if stored_topic != topic:
                raise ApiError("validation_failed")
            if status != "pending":
                return
            publish(delivery_id)
            connection.execute(
                update(events)
                .where(events.c.event_id == delivery_id)
                .values(
                    status="queued",
                    updated_at=datetime.now(UTC),
                    version=events.c.version + 1,
                )
            )

    def process(self, delivery_id: str) -> None:
        events = self.events
        with self.engine.begin() as connection:
            row = connection.execute(
                select(events.c.status)
                .where(events.c.event_id == delivery_id)
                .with_for_update()
            ).one_or_none()
            if row is None or row.status == "processed":
                return
            # A5 intentionally has no topic-specific business handler.
            connection.execute(
                update(events)
                .where(events.c.event_id == delivery_id)
                .values(
                    status="processed",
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
