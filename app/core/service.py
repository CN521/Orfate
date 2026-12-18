import base64
import json
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from uuid import uuid4

from sqlalchemy import MetaData, Table, func, insert, select, text, update
from sqlalchemy.engine import Engine

from app.core.crypto import Envelope
from app.core.logging import audit_value
from app.core.trace import append_event
from app.shopify.reversal import (
    linked_scope,
    plan_reversal,
    protect_local_values,
    retained_record,
    reverse_movements,
    source_impacts,
)

AUDIT_TABLES = frozenset({"operations", "change_history"})
TRACE_TABLES = frozenset(
    {
        "trace_events",
        "trace_event_objects",
        "trace_event_documents",
        "operation_reversals",
        "operation_effective",
        "admin_trace_events",
    }
)
SYSTEM_COLUMNS = frozenset({"id", "created_at", "updated_at", "version"})
QUANTITY_FIELDS = frozenset(
    {
        "quantity",
        "quantity_delta",
        "available_quantity",
        "warning_quantity",
        "points_delta",
    }
)
UNDO_LOCK_ORDER = {
    "purchase_orders": 0,
    "purchase_order_lines": 1,
    "products": 2,
    "variants": 3,
}


class WriteConflict(Exception):
    def __init__(self, table: str, record_id: int, expected: int, actual: int | None):
        self.table = table
        self.record_id = record_id
        self.expected = expected
        self.actual = actual
        super().__init__("Record version changed")


class ReasonRequired(ValueError):
    pass


def undoable_kind(row):
    return linked_scope(row) is not None or (
        not row["type"].startswith(
            (
                "approval.",
                "staff.",
                "permission.",
                "shopify.",
                "catalog.price",
                "catalog.publication",
                "inventory.",
                "ai.",
            )
        )
        and row["type"]
        not in {
            "undo",
            "emergency_stop",
            "procurement.receive",
            "intake.commit",
            "library.tag",
            "library.preset",
        }
    )


@dataclass(frozen=True)
class Actor:
    kind: str
    record_id: int | None = None


def visible_rows(table: Table, *, include_deleted: bool = False):
    query = select(table)
    if not include_deleted and "deleted_at" in table.c:
        return query.where(table.c.deleted_at.is_(None))
    return query


def _json_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return base64.b64encode(value).decode("ascii")
    raise TypeError("Unsupported database value in operation snapshot")


def _audit_json(value, field: str = ""):
    return json.loads(json.dumps(audit_value(value, field), default=_json_value))


def _restore_values(table: Table, values: dict) -> dict:
    restored = {}
    for key, value in values.items():
        data_type = table.c[key].type.python_type
        if value is not None:
            if data_type in (datetime, date):
                value = data_type.fromisoformat(value)
            elif data_type is bytes:
                value = base64.b64decode(value, validate=True)
            elif data_type is Decimal:
                value = Decimal(value)
        restored[key] = value
    return restored


class WriteUnit:
    def __init__(
        self, service, connection, actor, operation_no, batch_no, kind, reason
    ):
        self.service = service
        self.connection = connection
        self.actor = actor
        self.operation_no = operation_no
        self.batch_no = batch_no
        self.kind = kind
        self.reason = reason.strip() if reason else None
        self.now = service.clock()
        self.snapshots: dict[tuple[str, int], dict] = {}
        self.external_impacts: list[dict] = []
        self.trace_objects = []
        self.trace_documents = []
        self.trace_references = set()
        self.trace_result = "applied"

    def record(
        self, table: Table, record_id: int, *, lock: bool = False
    ) -> Mapping | None:
        statement = visible_rows(table, include_deleted=True).where(
            table.c.id == record_id
        )
        if lock:
            statement = statement.with_for_update()
        return self.connection.execute(statement).mappings().one_or_none()

    def _validate(self, table: Table, values: dict) -> None:
        if (
            self.service.tables.get(table.name) is not table
            or table.name in AUDIT_TABLES | TRACE_TABLES
        ):
            raise ValueError("Table is not registered for service writes")
        if values.keys() & SYSTEM_COLUMNS or values.keys() - set(table.c.keys()):
            raise ValueError("Invalid writable columns")
        if not self.reason and any(
            name.endswith("_minor") or name in QUANTITY_FIELDS for name in values
        ):
            raise ReasonRequired(
                "A reason is required for monetary or quantity changes"
            )

    def create(self, table: Table, values: dict) -> Mapping:
        self._validate(table, values)
        row = (
            self.connection.execute(insert(table).values(values).returning(*table.c))
            .mappings()
            .one()
        )
        self._record_change(table, None, row, values)
        return row

    def _change(self, table: Table, before: Mapping, values: dict) -> Mapping:
        changes = {key: value for key, value in values.items() if before[key] != value}
        if not changes:
            return before
        self._validate(table, changes)
        row = (
            self.connection.execute(
                update(table)
                .where(table.c.id == before["id"], table.c.version == before["version"])
                .values(**changes, version=before["version"] + 1, updated_at=self.now)
                .returning(*table.c)
            )
            .mappings()
            .one()
        )
        self._record_change(table, before, row, changes)
        return row

    def change(
        self, table: Table, record_id: int, expected_version: int, values: dict
    ) -> Mapping:
        self._validate(table, values)
        row = self.record(table, record_id, lock=True)
        if row is None or row["version"] != expected_version:
            raise WriteConflict(
                table.name, record_id, expected_version, row and row["version"]
            )
        if row.get("deleted_at") is not None:
            raise LookupError("Record is archived")
        return self._change(table, row, values)

    def recycle(self, table: Table, record_id: int, expected_version: int) -> Mapping:
        if "deleted_at" not in table.c:
            raise ValueError("This record cannot be recycled")
        if self.actor.record_id is None:
            raise ValueError("Archiving requires an identified actor")
        return self.change(
            table,
            record_id,
            expected_version,
            {"deleted_at": self.now, "deleted_by": self.actor.record_id},
        )

    def restore(self, table: Table, record_id: int, expected_version: int) -> Mapping:
        if "deleted_at" not in table.c:
            raise ValueError("This record cannot be restored")
        row = self.record(table, record_id, lock=True)
        if row is None or row["version"] != expected_version:
            raise WriteConflict(
                table.name, record_id, expected_version, row and row["version"]
            )
        if (
            row["deleted_at"] is None
            or row["deleted_at"] < self.now - self.service.retention
        ):
            raise ValueError("Record is outside the recycle bin retention period")
        return self._change(table, row, {"deleted_at": None, "deleted_by": None})

    def _write_history(self, table, record_id, field, old, new) -> None:
        private_tables = {
            "customers",
            "profiles",
            "births",
            "addresses",
            "readings",
            "reading_texts",
            "guest_readings",
            "shares",
            "share_codes",
            "gift_notices",
            "ecards",
            "admin_credentials",
            "admin_sessions",
        }
        safe_private_fields = {
            "status",
            "deleted_at",
            "deleted_by",
            "customer_id",
            "profile_id",
            "owner_customer_id",
            "lang",
            "generation",
            "retry_used",
        }
        audit_field = (
            "secret"
            if (table == "settings" and field == "value")
            or (table in private_tables and field not in safe_private_fields)
            else field
        )
        history_id = self.connection.execute(
            insert(self.service.tables["change_history"])
            .returning(self.service.tables["change_history"].c.id)
            .values(
                occurred_at=self.now,
                actor_type=self.actor.kind,
                actor_id=self.actor.record_id,
                table_name=table,
                record_id=record_id,
                field_name=field,
                old_value=_audit_json(old, audit_field),
                new_value=_audit_json(new, audit_field),
                reason=audit_value(self.reason),
                operation_no=self.operation_no,
                batch_no=self.batch_no,
            )
        ).scalar_one()
        self.trace_objects.append((table, record_id, field, history_id))
        if table == "approvals":
            self.trace_documents.append(("approval", record_id))
        elif table == "shopify_drift":
            self.trace_documents.append(("drift", record_id))

    def _record_change(self, table, before, after, fields) -> None:
        parent_fields = {
            "variants": ("products", "product_id"),
            "product_batches": ("products", "product_id"),
            "material_batches": ("materials", "material_id"),
            "purchase_order_lines": ("purchase_orders", "purchase_order_id"),
            "order_items": ("orders", "order_id"),
            "shipments": ("orders", "order_id"),
        }
        if table.name in parent_fields:
            parent, field = parent_fields[table.name]
            for row in (before, after):
                if row and row.get(field):
                    self.trace_references.add((parent, row[field]))
        key = (table.name, after["id"])
        snapshot = self.snapshots.setdefault(
            key,
            {
                "table": table.name,
                "id": after["id"],
                "before": None if before is None else {},
            },
        )
        for field in fields:
            old = before[field] if before is not None else None
            if snapshot["before"] is not None:
                snapshot["before"].setdefault(field, old)
            self._write_history(table.name, after["id"], field, old, after[field])
        if before is not None:
            snapshot.setdefault("before_version", before["version"])
        snapshot["after_version"] = after["version"]

    def finish(self) -> None:
        has_operation = bool(
            self.snapshots
            or self.external_impacts
            or any(item[3] is not None for item in self.trace_objects)
        )
        if has_operation:
            self._finish_operation()
        for impact in self.external_impacts:
            if impact.get("batch_key"):
                self.trace_documents.append(("batch", impact["batch_key"]))
        append_event(
            self.connection,
            self.actor.kind,
            self.actor.record_id,
            self.kind,
            result=self.trace_result,
            operation_no=self.operation_no if has_operation else None,
            batch_no=self.batch_no,
            objects=self.trace_objects,
            documents=self.trace_documents,
            references=sorted(self.trace_references),
            reason_code="operation_reason"
            if self.reason
            else "system_rule"
            if self.actor.kind == "system"
            else None,
        )

    def _finish_operation(self) -> None:
        raw = json.dumps(list(self.snapshots.values()), default=_json_value).encode()
        encrypted = self.service.cipher.encrypt(
            "snapshot", "operations", "before_snapshot", self.operation_no, raw
        )
        table = self.service.tables["operations"]
        self.connection.execute(
            insert(table)
            .inline()
            .values(
                operation_no=self.operation_no,
                batch_no=self.batch_no,
                actor_type=self.actor.kind,
                actor_id=self.actor.record_id,
                type=self.kind,
                before_snapshot={
                    "ciphertext": base64.b64encode(encrypted).decode("ascii")
                },
                external_impacts=_audit_json(self.external_impacts),
                status="active",
            )
        )


class ServiceLayer:
    def __init__(
        self,
        engine: Engine,
        cipher: Envelope,
        tables: dict[str, Table],
        *,
        retention_days=30,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.engine = engine
        self.cipher = cipher
        self.tables = tables
        self.retention = timedelta(days=retention_days)
        self.clock = clock

    @classmethod
    def from_database(cls, engine: Engine, cipher: Envelope, names: set[str]):
        metadata = MetaData()
        metadata.reflect(
            engine,
            only=sorted((names | AUDIT_TABLES) - TRACE_TABLES),
            resolve_fks=False,
        )
        Table("operation_effective", metadata, autoload_with=engine, resolve_fks=False)
        return cls(engine, cipher, dict(metadata.tables))

    @contextmanager
    def transaction(
        self,
        actor: Actor,
        kind: str,
        *,
        reason: str | None = None,
        batch_no: str | None = None,
    ) -> Iterator[WriteUnit]:
        with self.engine.begin() as connection:
            if batch_no is not None:
                connection.execute(
                    select(
                        func.pg_advisory_xact_lock(func.hashtextextended(batch_no, 0))
                    )
                )
            unit = WriteUnit(
                self, connection, actor, uuid4().hex, batch_no, kind, reason
            )
            yield unit
            unit.finish()

    def _read_snapshot(self, row: Mapping) -> list[dict]:
        payload = row["before_snapshot"]
        if not payload:
            raise ValueError("Operation snapshot is unavailable")
        return json.loads(
            self.cipher.decrypt(
                "snapshot",
                "operations",
                "before_snapshot",
                row["operation_no"],
                base64.b64decode(payload["ciphertext"], validate=True),
            )
        )

    def undo_conflicts(self, operation_numbers: list[str]) -> list[dict]:
        operations = self.tables["operation_effective"]
        with self.engine.connect() as connection:
            rows = connection.execute(
                select(operations)
                .where(operations.c.operation_no.in_(operation_numbers))
                .order_by(operations.c.id)
            ).mappings()
            latest = {}
            conflicts = set()
            for row in rows:
                for change in self._read_snapshot(row):
                    if retained_record(row, change["table"]):
                        continue
                    key = (change["table"], change["id"])
                    if key in latest and latest[key] != change.get("before_version"):
                        conflicts.add(key)
                    latest[key] = change["after_version"]
            for (name, record_id), expected in latest.items():
                if name not in self.tables:
                    conflicts.add((name, record_id))
                    continue
                table = self.tables[name]
                current = connection.scalar(
                    select(table.c.version).where(table.c.id == record_id)
                )
                if current != expected:
                    conflicts.add((name, record_id))
        return [
            {"table": name, "record_id": record_id}
            for name, record_id in sorted(conflicts)
        ]

    def undo_shopify_plan(self, operation_numbers: list[str]):
        table = self.tables["operation_effective"]
        with self.engine.connect() as connection:
            operations = (
                connection.execute(
                    select(table)
                    .where(table.c.operation_no.in_(operation_numbers))
                    .order_by(table.c.id)
                )
                .mappings()
                .all()
            )
            return plan_reversal(connection, operations, self._read_snapshot)

    def undo(
        self,
        actor: Actor,
        *,
        reason: str,
        operation_no: str | None = None,
        batch_no: str | None = None,
        can_edit: Callable[[Actor, str], bool] = lambda _actor, _table: False,
        authorize_linked: Callable[[WriteUnit, str], None] | None = None,
    ) -> list[dict]:
        if (operation_no is None) == (batch_no is None) or not reason.strip():
            raise ValueError("Select one operation or batch and supply a reason")
        if actor.record_id is None:
            raise PermissionError("Undo requires an identified actor")
        operations = self.tables["operations"]
        with self.transaction(actor, "undo", reason=reason) as unit:
            connection = unit.connection
            from app.core.emergency import lock_emergency

            lock_emergency(connection)
            if batch_no is not None:
                connection.execute(
                    select(
                        func.pg_advisory_xact_lock(func.hashtextextended(batch_no, 0))
                    )
                )
                condition = operations.c.batch_no == batch_no
            else:
                condition = operations.c.operation_no == operation_no
            ids = (
                connection.execute(
                    select(operations.c.id).where(condition).order_by(operations.c.id)
                )
                .scalars()
                .all()
            )
            for record_id in ids:
                connection.execute(
                    select(
                        func.pg_advisory_xact_lock(
                            func.hashtextextended(f"operation:{record_id}", 0)
                        )
                    )
                )
            # Keep the legacy row lock through the mixed-image compatibility period.
            connection.execute(
                select(operations.c.id)
                .where(operations.c.id.in_(ids))
                .order_by(operations.c.id)
                .with_for_update()
            ).all()
            effective = self.tables["operation_effective"]
            rows = (
                connection.execute(
                    select(effective)
                    .where(effective.c.id.in_(ids))
                    .order_by(effective.c.id)
                )
                .mappings()
                .all()
            )
            if not rows:
                raise LookupError("Operation not found")

            chains: dict[tuple[str, int], list[dict]] = {}
            derived: set[tuple[str, int]] = set()
            for row in rows:
                if (
                    row["status"] != "active"
                    or row["created_at"] < unit.now - self.retention
                ):
                    raise ValueError("Operation cannot be undone")
                if not undoable_kind(row):
                    raise ValueError(
                        "This operation must be changed through its own workflow"
                    )
                scope = linked_scope(row)
                if scope:
                    if authorize_linked is None:
                        raise PermissionError(
                            "Linked undo requires current module edit permission"
                        )
                    authorize_linked(unit, scope)
                own = (row["actor_type"], row["actor_id"]) == (
                    actor.kind,
                    actor.record_id,
                )
                for snapshot in self._read_snapshot(row):
                    name = snapshot["table"]
                    if retained_record(row, name):
                        continue
                    if not scope and not own and not can_edit(actor, name):
                        raise PermissionError("Module edit permission is required")
                    key = (name, snapshot["id"])
                    chains.setdefault(key, []).append(snapshot)
                    if (
                        row["type"] in {"composition.save", "composition.recalculate"}
                        and name == "product_compositions"
                        and snapshot["before"] is None
                    ):
                        derived.add(key)
                linked = source_impacts(row) if scope else []
                unit.external_impacts.extend(
                    impact
                    for impact in row["external_impacts"] or []
                    if impact not in linked
                )
            restorations = []
            lock_order = sorted(
                chains, key=lambda key: (UNDO_LOCK_ORDER.get(key[0], 4), *key)
            )
            for name, record_id in lock_order:
                changes = chains[name, record_id]
                table = self.tables[name]
                current = unit.record(table, record_id, lock=True)
                expected = changes[-1]["after_version"]
                if current is None or current["version"] != expected:
                    raise WriteConflict(
                        name, record_id, expected, current and current["version"]
                    )
                for earlier, later in pairwise(changes):
                    if earlier["after_version"] != later.get("before_version"):
                        raise WriteConflict(
                            name,
                            record_id,
                            earlier["after_version"],
                            later.get("before_version"),
                        )
                if changes[0]["before"] is None:
                    if (name, record_id) in derived and len(changes) == 1:
                        # Restore the product pointer while preserving the immutable revision.
                        continue
                    if "deleted_at" not in table.c or actor.record_id is None:
                        raise ValueError("Inserted record cannot be archived")
                    restored = {"deleted_at": unit.now, "deleted_by": actor.record_id}
                else:
                    restored = {}
                    for change in reversed(changes):
                        restored.update(_restore_values(table, change["before"]))
                restorations.append((table, current, restored))

            steps = plan_reversal(connection, rows, self._read_snapshot)
            if not chains and not steps:
                raise ValueError("Operation has no reversible records")
            for table, current, restored in restorations:
                unit._change(table, current, restored)

            reversal = None
            if steps:
                from app.shopify.outbox import enqueue

                key = f"undo-{unit.operation_no}"
                protect_local_values(connection, steps)
                state = enqueue(connection, key, steps)
                reverse_movements(unit, rows, key)
                reversal = {
                    "kind": "shopify_reversal",
                    "batch_key": key,
                    "status": state,
                }
                unit.external_impacts.append(reversal)
            for row in rows:
                added = [reversal] if reversal and linked_scope(row) else []
                connection.execute(
                    text(
                        "INSERT INTO operation_reversals(original_operation_no,undo_operation_no,occurred_at,external_impacts) VALUES (:original,:undo,:time,CAST(:impacts AS jsonb))"
                    ),
                    {
                        "original": row["operation_no"],
                        "undo": unit.operation_no,
                        "time": unit.now,
                        "impacts": json.dumps(added),
                    },
                )
                unit.trace_documents.append(("undo", row["operation_no"]))
                external = row["external_impacts"] or []
                if reversal and linked_scope(row):
                    external = [*external, reversal]
                connection.execute(
                    update(operations)
                    .where(operations.c.id == row["id"])
                    .values(
                        status="undone",
                        version=operations.c.version + 1,
                        updated_at=unit.now,
                        external_impacts=external,
                    )
                )
                unit._write_history(
                    "operations", row["id"], "status", "active", "undone"
                )
            return unit.external_impacts
