import logging

from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select

from app.core.service import Actor, ServiceLayer, WriteUnit

STOP_KEY = "emergency_stop"
STOP_CACHE_KEY = "orfate:emergency_stop"


def lock_emergency(connection) -> None:
    connection.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(STOP_KEY, 0)))
    )


class EmergencyStop:
    def __init__(self, cache: Redis, service: ServiceLayer | None = None):
        self.cache = cache
        self.service = service

    def database_status(self, connection) -> bool:
        if self.service is None:
            raise RuntimeError("Database authority is required")
        table = self.service.tables["settings"]
        value = connection.execute(
            select(table.c.value).where(table.c.setting_key == STOP_KEY)
        ).scalar_one_or_none()
        return value is not None and value is not False

    def is_stopped(self) -> bool:
        if self.service is not None:
            with self.service.engine.connect() as connection:
                return self.database_status(connection)
        try:
            return self.cache.get(STOP_CACHE_KEY) not in (b"0", "0")
        except RedisError:
            return True

    def sync_cache(self) -> bool:
        if self.service is None:
            raise RuntimeError("Database authority is required")
        try:
            with self.service.engine.begin() as connection:
                lock_emergency(connection)
                self.cache.set(
                    STOP_CACHE_KEY, "1" if self.database_status(connection) else "0"
                )
        except RedisError:
            logging.getLogger(__name__).warning("emergency.cache_sync_failed")
            return False
        return True

    def activate(self, actor: Actor, *, permitted: bool, reason: str) -> bool:
        if not permitted or actor.kind != "staff" or actor.record_id is None:
            raise PermissionError("Emergency stop permission is required")
        if not reason.strip():
            raise ValueError("A reason is required")
        if self.service is None:
            raise RuntimeError("Database authority is required")
        with self.service.transaction(actor, "emergency_stop", reason=reason) as unit:
            lock_emergency(unit.connection)
            staff = self.service.tables["staff"]
            row = unit.record(staff, actor.record_id, lock=True)
            if (
                not row
                or row["status"] != "active"
                or row["deleted_at"] is not None
                or row["level"] not in ("admin", "super_admin")
            ):
                raise PermissionError("An active administrator is required")
            if not self.database_status(unit.connection):
                self._write(unit, True)
                unit.create(
                    self.service.tables["alerts"],
                    {
                        "type": STOP_KEY,
                        "severity": "urgent",
                        "content": "Emergency stop activated",
                        "status": "open",
                    },
                )
        return self.sync_cache()

    def _write(self, unit: WriteUnit, stopped: bool) -> None:
        table = unit.service.tables["settings"]
        values = {
            "value": stopped,
            "modified_by": unit.actor.record_id,
            "modified_at": unit.now,
        }
        row = unit.connection.execute(
            select(table.c.id, table.c.version).where(table.c.setting_key == STOP_KEY)
        ).one_or_none()
        if row:
            unit.change(table, row.id, row.version, values)
        else:
            unit.create(table, {"setting_key": STOP_KEY, **values})
