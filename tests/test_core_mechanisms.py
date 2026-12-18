import logging
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from redis import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import URL, create_engine, select
from uvicorn.logging import AccessFormatter

from app.admin_system.approval_policy import (
    Request,
    Rule,
    can_approve,
    execute_at,
    required_approval,
)
from app.admin_system.approvals import ApprovalService
from app.core.crypto import Envelope, KeyedHasher, WrappedKey
from app.core.emergency import STOP_CACHE_KEY, EmergencyStop
from app.core.errors import ApiError
from app.core.http import create_api
from app.core.logging import RedactingFilter
from app.core.service import (
    Actor,
    ReasonRequired,
    ServiceLayer,
    WriteConflict,
    visible_rows,
)


class TestMaster:
    __test__ = False

    def __init__(self):
        self.cipher = AESGCM.generate_key(bit_length=256)

    def wrap(self, value, *, context):
        nonce = os.urandom(12)
        return nonce + AESGCM(self.cipher).encrypt(nonce, value, context)

    def unwrap(self, value, *, context):
        return AESGCM(self.cipher).decrypt(value[:12], value[12:], context)


class KeyRing:
    def __init__(self, master):
        self.current = {}
        self.keys = {}
        for category in ("snapshot", "birth"):
            self.rotate(master, category)

    def rotate(self, master, category):
        key = WrappedKey.generate(master, uuid4(), f"data:{category}")
        self.keys[key.key_id] = key
        self.current[category] = key

    def active(self, category):
        return self.current[category]

    def by_id(self, key_id):
        return self.keys[key_id]


@pytest.fixture(scope="module")
def key_material():
    master = TestMaster()
    ring = KeyRing(master)
    return master, ring, Envelope(master, ring)


def test_ciphertext_is_bound_and_survives_rotation(key_material):
    master, ring, cipher = key_material
    data = os.urandom(48)
    old = cipher.encrypt("birth", "births", "birth_enc", 5, data)
    assert old != cipher.encrypt("birth", "births", "birth_enc", 5, data)
    ring.rotate(master, "birth")
    new = cipher.encrypt("birth", "births", "birth_enc", 5, data)
    assert old[1:17] != new[1:17]
    for value in (old, new):
        assert cipher.decrypt("birth", "births", "birth_enc", 5, value) == data
        with pytest.raises(InvalidTag):
            cipher.decrypt("birth", "births", "birth_enc", 6, value)
        with pytest.raises(InvalidTag):
            cipher.decrypt("birth", "births", "other", 5, value)
        with pytest.raises(InvalidTag):
            cipher.decrypt("birth", "other", "birth_enc", 5, value)
        with pytest.raises(InvalidTag):
            cipher.decrypt(
                "birth", "births", "birth_enc", 5, value[:-1] + bytes([value[-1] ^ 1])
            )


def test_keyed_hash_requires_separately_generated_key(key_material):
    master, ring, _ = key_material
    with pytest.raises(ValueError):
        KeyedHasher(master, ring.active("birth"))
    key = WrappedKey.generate(master, uuid4(), "hash")
    hasher = KeyedHasher(master, key)
    raw = os.urandom(16)
    assert len(hasher.digest("email", raw)) == 32
    assert hasher.digest("email", raw) == hasher.digest("email", raw)
    assert hasher.digest("email", raw) != hasher.digest("phone", raw)


def test_log_filter_discards_inputs_extras_and_exception_text():
    generated = {
        "birth": "1987-02-19 13:45 Hong Kong",
        "email": "a4-generated@example.test",
        "phone": "+1 202 555 0118",
        "address": "721 Synthetic Street",
        "random_code": uuid4().hex,
    }
    sanitizer = RedactingFilter()
    formatter = logging.Formatter("%(message)s %(birth)s %(address)s %(random_code)s")
    try:
        raise ValueError(repr(generated))
    except ValueError as error:
        record = logging.LogRecord(
            "test",
            logging.ERROR,
            __file__,
            1,
            "User input: %s",
            (generated,),
            (ValueError, error, error.__traceback__),
        )
    record.__dict__.update(generated)
    assert sanitizer.filter(record)
    formatted = formatter.format(record)
    assert all(value not in formatted for value in generated.values())
    assert formatted.count("[redacted]") == 4


def test_api_returns_documented_error_envelopes():
    api = create_api()

    @api.get("/v1/fixture")
    def route(count: int):
        if count:
            raise ApiError("not_found")
        raise RuntimeError("generated sensitive exception")

    client = TestClient(api, raise_server_exceptions=False)
    invalid = client.get("/v1/fixture?count=generated")
    assert invalid.status_code == 422
    assert invalid.headers["X-Orfate-Api-Version"] == "1"
    assert invalid.json()["error"]["details"] == {"fields": ["count"]}
    assert "generated" not in invalid.text
    assert client.get("/v1/fixture?count=1").json()["error"]["code"] == "not_found"
    unexpected = client.get("/v1/fixture?count=0")
    assert unexpected.status_code == 500
    assert "generated" not in unexpected.text
    assert unexpected.json()["error"]["code"] == "internal_error"


def test_access_log_retains_protocol_information_without_private_path():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        "raw",
        ("192.0.2.20:1234", "GET", "/v1/item?email=synthetic@example.test", "1.1", 200),
        None,
    )
    sanitizer = RedactingFilter()
    assert sanitizer.filter(record) and sanitizer.filter(record)
    line = AccessFormatter("%(client_addr)s %(request_line)s %(status_code)s").format(
        record
    )
    assert "GET" in line and "200" in line
    assert "192.0.2.20" not in line and "synthetic@example.test" not in line


def test_approval_thresholds_modes_and_time():
    request = Request("price.bulk_update", 1, False, "ops", 21, -31.0)
    low = Rule(request.action, "supervisor", priority=1)
    high = Rule(
        request.action,
        "role",
        priority=2,
        when={"min_count": 21, "min_change_pct": 30, "departments": ["ops"]},
        approver_role="finance",
    )
    assert required_approval(request, [low, high]) == high
    assert (
        required_approval(Request(request.action, 1, True), []).mode
        == "two_super_admins"
    )
    assert required_approval(Request("unknown", 1, False), []).mode == "supervisor"
    locked = required_approval(
        Request("key.master_rotate", 1, True), [Rule("key.master_rotate", "none")]
    )
    assert locked.mode == "two_super_admins"
    assert locked.cooldown_minutes == 10
    with pytest.raises(ValueError):
        required_approval(Request("key.master_rotate", 1, True), [], locked_cooldown=9)
    assert not can_approve(
        Rule(request.action, "two_person"),
        request,
        reviewer_id=1,
        reviewer_is_super=True,
        reviewer_roles=set(),
        is_supervisor=True,
        can_edit_module=True,
    )
    assert not can_approve(
        Rule(request.action, "two_person"),
        request,
        reviewer_id=2,
        reviewer_is_super=False,
        reviewer_roles=set(),
        is_supervisor=False,
        can_edit_module=False,
    )
    instant = datetime.now(UTC)
    assert execute_at(locked, instant, instant) == instant + timedelta(minutes=10)
    with pytest.raises(ValueError):
        execute_at(locked, instant, instant + timedelta(days=91))


BUSINESS_TABLES = {
    "staff",
    "approvals",
    "approval_rules",
    "alerts",
    "settings",
    "categories",
    "products",
    "variants",
}


@pytest.fixture(scope="module")
def services(database, key_material):
    parameters = conninfo_to_dict(database)
    engines = {
        role: create_engine(
            URL.create(
                "postgresql+psycopg",
                username=role,
                host=parameters["host"],
                port=int(parameters["port"]),
                database=parameters["dbname"],
            ),
            hide_parameters=True,
        )
        for role in ("postgres", "role_admin", "role_worker")
    }
    try:
        admin = ServiceLayer.from_database(
            engines["role_admin"], key_material[2], BUSINESS_TABLES
        )
        worker = ServiceLayer.from_database(
            engines["role_worker"], key_material[2], BUSINESS_TABLES
        )
        yield admin, worker, engines["postgres"]
    finally:
        for engine in engines.values():
            engine.dispose()


@pytest.fixture
def cache():
    port = os.environ.get("ORFATE_TEST_REDIS_PORT")
    if not port:
        pytest.skip("A4 emergency stop tests require disposable Redis")
    with Redis(host="127.0.0.1", port=int(port), socket_timeout=2) as connection:
        connection.delete(STOP_CACHE_KEY)
        yield connection
        connection.delete(STOP_CACHE_KEY)


def add_staff(service, count):
    people = []
    with service.transaction(Actor("system"), "fixture") as unit:
        for _ in range(count):
            row = unit.create(
                service.tables["staff"],
                {
                    "account": uuid4().hex,
                    "level": "super_admin",
                    "status": "active",
                },
            )
            people.append(Actor("staff", row["id"]))
    return people


def add_category(service, actor):
    with service.transaction(actor, "category.create") as unit:
        return unit.create(service.tables["categories"], {"name": uuid4().hex})


def test_atomic_audit_recycle_and_batch_undo(services):
    service, _, owner = services
    actor, other = add_staff(service, 2)
    categories = service.tables["categories"]
    first = add_category(service, actor)
    second = add_category(service, actor)
    original_id = None
    with (
        pytest.raises(RuntimeError),
        service.transaction(actor, "test.rollback") as unit,
    ):
        original_id = unit.operation_no
        unit.change(categories, first["id"], 1, {"name": "uncommitted"})
        raise RuntimeError("abort")
    with owner.connect() as connection:
        assert (
            connection.execute(
                select(categories.c.name).where(categories.c.id == first["id"])
            ).scalar_one()
            == first["name"]
        )
        history = service.tables["change_history"]
        assert (
            connection.execute(
                select(history.c.id).where(history.c.operation_no == original_id)
            ).first()
            is None
        )
    batch = uuid4().hex
    with service.transaction(actor, "category.edit", batch_no=batch) as unit:
        unit.change(categories, first["id"], 1, {"name": "edit1"})
        unit.external_impacts.append({"type": "shopify_change"})
    with service.transaction(actor, "category.edit", batch_no=batch) as unit:
        unit.change(categories, first["id"], 2, {"name": "edit2"})
        unit.recycle(categories, second["id"], 1)
    with owner.connect() as connection:
        assert (
            connection.execute(
                visible_rows(categories).where(categories.c.id == second["id"])
            ).first()
            is None
        )
    with pytest.raises(PermissionError):
        service.undo(other, batch_no=batch, reason="unauthorized")
    assert service.undo(actor, batch_no=batch, reason="reverse batch") == [
        {"type": "shopify_change"}
    ]
    with owner.connect() as connection:
        assert (
            connection.execute(
                select(categories.c.name).where(categories.c.id == first["id"])
            ).scalar_one()
            == first["name"]
        )
        assert (
            connection.execute(
                visible_rows(categories).where(categories.c.id == second["id"])
            ).first()
            is not None
        )


def test_conflict_does_not_partially_undo_batch_and_money_requires_reason(services):
    service, _, owner = services
    actor = add_staff(service, 1)[0]
    categories = service.tables["categories"]
    initial = add_category(service, actor)
    later = add_category(service, actor)
    batch = uuid4().hex
    with service.transaction(actor, "category.edit", batch_no=batch) as unit:
        unit.change(categories, initial["id"], 1, {"name": "keep my batch value"})
        unit.change(categories, later["id"], 1, {"name": "batch"})
    with service.transaction(actor, "category.edit") as unit:
        unit.change(categories, later["id"], 2, {"name": "concurrent update"})
    with pytest.raises(WriteConflict):
        service.undo(actor, reason="change", batch_no=batch)
    with owner.connect() as connection:
        assert (
            connection.execute(
                select(categories.c.name).where(categories.c.id == initial["id"])
            ).scalar_one()
            == "keep my batch value"
        )
    with (
        pytest.raises(ReasonRequired),
        service.transaction(actor, "price.update") as unit,
    ):
        unit.create(service.tables["variants"], {"price_minor": 80})


def test_approval_execution_freeze_and_emergency_recovery(services, cache, monkeypatch):
    service, worker, _ = services
    requester, reviewer, third = add_staff(service, 3)
    emergency = EmergencyStop(cache, service)
    worker_stop = EmergencyStop(cache, worker)
    public_check = EmergencyStop(cache)
    assert public_check.is_stopped()
    assert emergency.sync_cache()
    assert not public_check.is_stopped()
    assert emergency.activate(requester, permitted=True, reason="test stop")
    assert emergency.is_stopped() and public_check.is_stopped()

    no_op = {"system.rollback": lambda _unit, _approval: None}
    admin_approvals = ApprovalService(service, emergency, no_op)
    worker_approvals = ApprovalService(worker, worker_stop, no_op)
    locked = admin_approvals.submit(
        requester, "system.rollback", {}, reason="test snapshot"
    )
    with pytest.raises(PermissionError):
        admin_approvals.approve(requester, locked["id"], reauthenticated=True)
    locked = admin_approvals.approve(reviewer, locked["id"], reauthenticated=True)
    assert locked["status"] == "cooling_off"
    assert worker_approvals.execute_due(locked["id"])["status"] == "cooling_off"
    with pytest.raises(PermissionError, match="Emergency stop"):
        admin_approvals.expedite(
            third, locked["id"], hardware_verified=True, reason="test urgency"
        )
    due = locked["execute_after"]
    monkeypatch.setattr(service, "clock", lambda: due)
    monkeypatch.setattr(worker, "clock", lambda: due)
    assert worker_approvals.execute_due(locked["id"])["status"] == "held"

    release = admin_approvals.submit(
        requester, "emergency_stop.release", {}, reason="test release"
    )
    admin_approvals.approve(reviewer, release["id"], reauthenticated=True)
    assert worker_approvals.execute_due(release["id"])["status"] == "executed"
    assert not emergency.is_stopped() and not public_check.is_stopped()
    assert worker_approvals.execute_due(locked["id"])["status"] == "held"
    assert (
        admin_approvals.confirm_held(third, locked["id"], reason="test confirms")[
            "status"
        ]
        == "executed"
    )

    freeze = admin_approvals.submit(
        requester,
        "staff.freeze",
        {},
        target=("staff", third.record_id),
        reason="test freeze",
    )
    with pytest.raises(PermissionError):
        admin_approvals.approve(third, freeze["id"])
    assert admin_approvals.approve(reviewer, freeze["id"])["status"] == "executed"
    with pytest.raises(PermissionError):
        admin_approvals.submit(third, "system.rollback", {}, reason="frozen")
    unfreeze = admin_approvals.submit(
        requester,
        "staff.unfreeze",
        {},
        target=("staff", third.record_id),
        reason="test unfreeze",
    )
    assert admin_approvals.approve(reviewer, unfreeze["id"])["status"] == "executed"


def test_redis_only_check_fails_closed(monkeypatch):
    with Redis() as cache:

        def unavailable(_key):
            raise RedisConnectionError("offline")

        monkeypatch.setattr(cache, "get", unavailable)
        assert EmergencyStop(cache).is_stopped()


def test_locked_rule_write_and_scheduled_reminders(services, cache, monkeypatch):
    service, worker, owner = services
    requester, reviewer, third = add_staff(service, 3)
    now = datetime.now(UTC)
    monkeypatch.setattr(service, "clock", lambda: now)
    monkeypatch.setattr(worker, "clock", lambda: now)
    admin = ApprovalService(service, EmergencyStop(cache, service))
    runner = ApprovalService(worker, EmergencyStop(cache, worker))
    operation = admin.submit(
        requester,
        "approval_rule.update",
        {"rule": {"action": "price.update", "mode": "supervisor"}},
        reason="test rule update",
    )
    admin.approve(reviewer, operation["id"], reauthenticated=True)
    with pytest.raises(PermissionError):
        admin.expedite(
            reviewer,
            operation["id"],
            hardware_verified=True,
            reason="not a third admin",
        )
    with pytest.raises(PermissionError):
        admin.expedite(
            third, operation["id"], hardware_verified=False, reason="requires hardware"
        )
    now += timedelta(minutes=10)
    assert runner.execute_due(operation["id"])["status"] == "executed"
    rules = service.tables["approval_rules"]
    with owner.connect() as connection:
        assert (
            connection.execute(
                select(rules.c.approval_method).where(
                    rules.c.operation_key == "price.update"
                )
            ).scalar_one()
            == "supervisor"
        )

    scheduled = admin.submit(
        requester,
        "price.update",
        {},
        reason="test scheduled",
        scheduled_at=now + timedelta(hours=26),
    )
    admin.approve(reviewer, scheduled["id"], reauthenticated=True)
    now += timedelta(hours=2)
    runner.run_jobs()
    runner.run_jobs()
    now += timedelta(hours=23)
    runner.run_jobs()
    approvals = service.tables["approvals"]
    with owner.connect() as connection:
        assert connection.execute(
            select(approvals.c.reminders_sent).where(approvals.c.id == scheduled["id"])
        ).scalar_one() == [1, 24]
    assert (
        admin.cancel(third, scheduled["id"], reason="test cancel")["status"]
        == "cancelled"
    )
    now += timedelta(hours=1)
    assert runner.execute_due(scheduled["id"])["status"] == "cancelled"


def test_expedite_executes_once_and_target_version_blocks_stale_approval(
    services, cache
):
    service, _, _ = services
    requester, reviewer, third = add_staff(service, 3)
    pay = []
    admin = ApprovalService(
        service,
        EmergencyStop(cache, service),
        {"system.rollback": lambda _unit, row: pay.append(row["id"])},
    )
    job = admin.submit(requester, "system.rollback", {}, reason="test expedite")
    admin.approve(reviewer, job["id"], reauthenticated=True)
    result = admin.expedite(
        third, job["id"], hardware_verified=True, reason="test hardware"
    )
    assert result["expedited_by"] == third.record_id and result["status"] == "executed"
    admin.execute_due(job["id"])
    assert pay == [job["id"]]

    category = add_category(service, requester)
    outdated = admin.submit(
        requester,
        "system.rollback",
        {},
        target=("categories", category["id"]),
        reason="test target version",
    )
    admin.approve(reviewer, outdated["id"], reauthenticated=True)
    with service.transaction(requester, "category.update") as unit:
        unit.change(service.tables["categories"], category["id"], 1, {"name": "latest"})
    result = admin.expedite(
        third, outdated["id"], hardware_verified=True, reason="test conflict"
    )
    assert result["status"] == "held" and result["held_reason"] == "target_changed"
    assert pay == [job["id"]]


def test_wo11_undo_bridge_and_concurrent_batch_compatibility(services):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy import text

    service, _, owner = services
    actor = add_staff(service, 1)[0]
    categories = service.tables["categories"]
    first = add_category(service, actor)
    batch = uuid4().hex
    with service.transaction(actor, "category.edit", batch_no=batch) as unit:
        unit.change(categories, first["id"], 1, {"name": uuid4().hex})
        number = unit.operation_no

    barrier = Barrier(2)

    def undo_once(**args):
        barrier.wait(timeout=5)
        try:
            service.undo(actor, reason="concurrency fixture", **args)
        except (ValueError, WriteConflict):
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(undo_once, operation_no=number)
        two = pool.submit(undo_once, batch_no=batch)
        assert sorted([one.result(timeout=10), two.result(timeout=10)]) == [False, True]

    with owner.connect() as db:
        for table in ("operations", "operation_effective"):
            assert db.execute(
                text(f"SELECT status,version FROM {table} WHERE operation_no=:no"),
                {"no": number},
            ).one() == ("undone", 2)
        assert (
            db.scalar(
                text(
                    "SELECT count(*) FROM operation_reversals WHERE original_operation_no=:no"
                ),
                {"no": number},
            )
            == 1
        )

    second = add_category(service, actor)
    with service.transaction(actor, "category.edit") as unit:
        unit.change(categories, second["id"], 1, {"name": uuid4().hex})
        legacy_number = unit.operation_no
    # Simulate the previous image's transaction using its row lock and UPDATE.
    with service.engine.begin() as db:
        assert (
            db.scalar(
                text("SELECT status FROM operations WHERE operation_no=:no FOR UPDATE"),
                {"no": legacy_number},
            )
            == "active"
        )
        db.execute(
            text(
                "UPDATE categories SET name=:name,version=version+1,updated_at=now() WHERE id=:id"
            ),
            {"name": second["name"], "id": second["id"]},
        )
        db.execute(
            text(
                "UPDATE operations SET status='undone',version=version+1,updated_at=now() WHERE operation_no=:no"
            ),
            {"no": legacy_number},
        )
    with owner.connect() as db:
        assert db.execute(
            text(
                "SELECT status,version FROM operation_effective WHERE operation_no=:no"
            ),
            {"no": legacy_number},
        ).one() == ("undone", 2)
        assert (
            db.scalar(
                text(
                    "SELECT count(*) FROM operation_reversals WHERE original_operation_no=:no"
                ),
                {"no": legacy_number},
            )
            == 0
        )
    with pytest.raises(ValueError, match="cannot be undone"):
        service.undo(actor, operation_no=legacy_number, reason="already undone")


def test_wo11_field_history_and_trace_event_are_atomic(services):
    from sqlalchemy import text

    service, _, owner = services
    actor = add_staff(service, 1)[0]
    category = add_category(service, actor)
    with service.transaction(actor, "category.edit", reason="fixture") as unit:
        operation = unit.operation_no
        unit.change(
            service.tables["categories"], category["id"], 1, {"name": "trace fixture"}
        )
    with owner.connect() as db:
        result = db.execute(
            text("""SELECT e.action,e.result,o.object_id,h.field_name
            FROM trace_events e JOIN trace_event_objects o ON e.id=o.event_id
            JOIN change_history h ON h.id=o.change_history_id WHERE e.operation_no=:no"""),
            {"no": operation},
        ).all()
        assert result == [("category.edit", "applied", str(category["id"]), "name")]
    with (
        pytest.raises(RuntimeError),
        service.transaction(actor, "category.edit") as unit,
    ):
        aborted = unit.operation_no
        unit.change(service.tables["categories"], category["id"], 2, {"name": "abort"})
        raise RuntimeError("rollback")
    with owner.connect() as db:
        assert (
            db.scalar(
                text("SELECT count(*) FROM trace_events WHERE operation_no=:no"),
                {"no": aborted},
            )
            == 0
        )
        assert (
            db.scalar(
                text("SELECT count(*) FROM change_history WHERE operation_no=:no"),
                {"no": aborted},
            )
            == 0
        )


@pytest.mark.parametrize("old_first", [True, False])
def test_wo11_mixed_image_concurrent_undo(services, old_first):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep

    from sqlalchemy import text

    service, _, owner = services
    actor = add_staff(service, 1)[0]
    original = add_category(service, actor)
    with service.transaction(actor, "category.edit") as unit:
        unit.change(
            service.tables["categories"], original["id"], 1, {"name": uuid4().hex}
        )
        number = unit.operation_no
    locked = Event()
    release = Event()

    def old_image():
        with service.engine.begin() as db:
            row = db.execute(
                text("SELECT status FROM operations WHERE operation_no=:no FOR UPDATE"),
                {"no": number},
            ).one()
            if old_first:
                locked.set()
                assert release.wait(timeout=10)
            if row.status != "active":
                return False
            db.execute(
                text(
                    "UPDATE categories SET name=:name,version=version+1,updated_at=now() WHERE id=:id"
                ),
                {"name": original["name"], "id": original["id"]},
            )
            db.execute(
                text(
                    "UPDATE operations SET status='undone',version=version+1,updated_at=now() WHERE operation_no=:no"
                ),
                {"no": number},
            )
            return True

    def new_image():
        try:
            service.undo(actor, operation_no=number, reason="mixed image fixture")
        except ValueError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        if old_first:
            old = pool.submit(old_image)
            assert locked.wait(timeout=5)
            new = pool.submit(new_image)
            try:
                with owner.connect() as db:
                    deadline = monotonic() + 5
                    while not db.scalar(
                        text(
                            "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE wait_event_type='Lock' AND query LIKE '%FOR UPDATE%' AND datname=current_database())"
                        )
                    ):
                        assert monotonic() < deadline
                        sleep(0.02)
                        db.execute(text("SELECT pg_stat_clear_snapshot()"))
            finally:
                release.set()
            assert old.result(timeout=10) and not new.result(timeout=10)
        else:
            new = pool.submit(new_image)
            assert new.result(timeout=10)
            old = pool.submit(old_image)
            assert not old.result(timeout=10)
    with owner.connect() as db:
        assert db.execute(
            text(
                "SELECT status,version FROM operation_effective WHERE operation_no=:no"
            ),
            {"no": number},
        ).one() == ("undone", 2)
        assert (
            db.scalar(
                text("SELECT version FROM categories WHERE id=:id"),
                {"id": original["id"]},
            )
            == 3
        )


def test_wo11_redaction_and_append_failure_roll_back(services, monkeypatch):
    from sqlalchemy import text

    service, _, owner = services
    actor = add_staff(service, 1)[0]
    category = add_category(service, actor)
    with service.transaction(actor, "category.edit") as unit:
        operation = unit.operation_no
        unit.change(
            service.tables["categories"],
            category["id"],
            1,
            {"name": "https://example.test/pay/synthetic-token"},
        )
    with owner.connect() as db:
        assert (
            db.scalar(
                text("SELECT new_value FROM change_history WHERE operation_no=:no"),
                {"no": operation},
            )
            == "[redacted]"
        )

    def unavailable(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr("app.core.service.append_event", unavailable)
    with (
        pytest.raises(RuntimeError, match="audit unavailable"),
        service.transaction(actor, "category.edit") as unit,
    ):
        aborted = unit.operation_no
        unit.change(
            service.tables["categories"],
            category["id"],
            2,
            {"name": "must rollback"},
        )
    with owner.connect() as db:
        assert (
            db.scalar(
                text("SELECT count(*) FROM operations WHERE operation_no=:no"),
                {"no": aborted},
            )
            == 0
        )
        assert (
            db.scalar(
                text("SELECT version FROM categories WHERE id=:id"),
                {"id": category["id"]},
            )
            == 2
        )


@pytest.mark.parametrize("invalid_key", [None, b"short"])
def test_wo11_invalid_trace_key_rolls_back(services, invalid_key):
    from sqlalchemy import text

    from app.core.trace import authenticate_context, request_trace

    service, _, owner = services
    actor = add_staff(service, 1)[0]
    category = add_category(service, actor)
    token = request_trace.set({})
    try:
        with (
            pytest.raises(ValueError, match="Trace digest key unavailable"),
            service.transaction(actor, "category.edit") as unit,
        ):
            operation = unit.operation_no
            unit.change(
                service.tables["categories"],
                category["id"],
                1,
                {"name": "must rollback"},
            )
            authenticate_context(
                actor.record_id, invalid_key, b"s" * 32, address="192.0.2.1"
            )
    finally:
        request_trace.reset(token)
    with owner.connect() as db:
        assert (
            db.scalar(
                text("SELECT version FROM categories WHERE id=:id"),
                {"id": category["id"]},
            )
            == 1
        )
        assert (
            db.scalar(
                text("SELECT count(*) FROM change_history WHERE operation_no=:no"),
                {"no": operation},
            )
            == 0
        )
        assert (
            db.scalar(
                text("SELECT count(*) FROM trace_events WHERE operation_no=:no"),
                {"no": operation},
            )
            == 0
        )
