from uuid import uuid4

import psycopg
import pytest
from psycopg import errors, sql
from psycopg.types.json import Jsonb

TRACE_COLUMNS = {
    "trace_events": "action",
    "trace_event_objects": "relation",
    "trace_event_documents": "document_type",
    "operation_reversals": "external_impacts",
}
TRACE_TABLES = tuple(TRACE_COLUMNS)


def test_trace_migration_is_additive_and_append_only(database):
    with psycopg.connect(database, user="role_migrate", autocommit=True) as owner:
        assert owner.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0034",
        )
        assert owner.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgrelid = 'operations'::regclass AND tgname = 'operations_append_only'"
        ).fetchone() == (1,)
        for table, field in TRACE_COLUMNS.items():
            for statement in (
                sql.SQL("UPDATE {} SET {} = {}").format(
                    sql.Identifier(table), sql.Identifier(field), sql.Identifier(field)
                ),
                sql.SQL("DELETE FROM {}").format(sql.Identifier(table)),
                sql.SQL("TRUNCATE {} CASCADE").format(sql.Identifier(table)),
            ):
                with pytest.raises(errors.ObjectNotInPrerequisiteState):
                    owner.execute(statement)

    for role in (
        "role_admin",
        "role_worker",
        "role_storefront",
        "role_intake",
        "role_readonly",
    ):
        with psycopg.connect(database, user=role) as connection:
            for table in TRACE_TABLES:
                assert connection.execute(
                    "SELECT has_table_privilege(current_user, %s, 'UPDATE'), has_table_privilege(current_user, %s, 'DELETE'), has_table_privilege(current_user, %s, 'TRUNCATE')",
                    (table, table, table),
                ).fetchone() == (False, False, False)
            assert connection.execute(
                "SELECT has_table_privilege(current_user, 'trace_events', 'INSERT')"
            ).fetchone() == (role in {"role_admin", "role_worker", "role_intake"},)
            assert connection.execute(
                "SELECT has_table_privilege(current_user, 'operation_reversals', 'INSERT')"
            ).fetchone() == (role == "role_admin",)
            assert connection.execute(
                "SELECT has_table_privilege(current_user, 'operations', 'UPDATE')"
            ).fetchone() == (False,)


def test_trace_event_device_boundaries_and_associations(database):
    event_no = uuid4()
    with psycopg.connect(database, user="role_admin", autocommit=True) as admin:
        event_id = admin.execute(
            """
            INSERT INTO trace_events(event_no, actor_type, actor_id, action, result, source,
                device_context_status, session_hash, network_hash)
            VALUES (%s,'staff',1,'trace.fixture','applied','admin_user','captured',%s,%s)
            RETURNING id
            """,
            (event_no, b"s" * 32, b"n" * 32),
        ).fetchone()[0]
        admin.execute(
            "INSERT INTO trace_event_objects(event_id,object_type,object_id,relation) VALUES (%s,'products','1','direct')",
            (event_id,),
        )
        admin.execute(
            "INSERT INTO trace_event_documents(event_id,document_type,document_ref) VALUES (%s,'approval','1')",
            (event_id,),
        )
        with pytest.raises(errors.UniqueViolation):
            admin.execute(
                "INSERT INTO trace_event_objects(event_id,object_type,object_id,relation) VALUES (%s,'products','1','direct')",
                (event_id,),
            )
        assert admin.execute(
            "SELECT event_no, device_context_status FROM admin_trace_events WHERE id=%s",
            (event_id,),
        ).fetchone() == (event_no, "captured")
        with pytest.raises(errors.InsufficientPrivilege):
            admin.execute("SELECT network_hash FROM trace_events")
        with pytest.raises(errors.UndefinedColumn):
            admin.execute("SELECT network_hash FROM admin_trace_events")
        with pytest.raises(errors.UndefinedColumn):
            admin.execute("SELECT ip_enc FROM trace_events")
        with pytest.raises(errors.CheckViolation):
            admin.execute(
                """
                INSERT INTO trace_events(event_no, actor_type, action, result, source,
                    device_context_status, network_hash)
                VALUES (%s,'unknown','auth.fixture','rejected','unknown','unavailable',%s)
                """,
                (uuid4(), b"n" * 32),
            )
        with pytest.raises(errors.CheckViolation):
            admin.execute(
                """
                INSERT INTO trace_events(event_no, actor_type, actor_id, action, result, source,
                    device_context_status, session_hash)
                VALUES (%s,'staff',1,'trace.fixture','applied','admin_user','captured',%s)
                """,
                (uuid4(), b"short"),
            )


def test_effective_operations_support_legacy_and_append_only_reversal(database):
    original, legacy, undo = (uuid4().hex for _ in range(3))
    old_impact = [{"kind": "fixture_original"}]
    new_impact = [{"kind": "fixture_reversal"}]
    with psycopg.connect(database, user="role_admin", autocommit=True) as admin:
        for reference in (original, legacy):
            admin.execute(
                "INSERT INTO operations(operation_no,actor_type,actor_id,type,status,version,external_impacts) VALUES (%s,'staff',1,'fixture',%s,%s,%s)",
                (
                    reference,
                    "undone" if reference == legacy else "active",
                    2 if reference == legacy else 1,
                    Jsonb(
                        old_impact + new_impact if reference == legacy else old_impact
                    ),
                ),
            )
        with admin.transaction():
            admin.execute(
                "INSERT INTO operation_reversals(original_operation_no,undo_operation_no,external_impacts) VALUES (%s,%s,%s)",
                (original, undo, Jsonb(new_impact)),
            )
            admin.execute(
                "INSERT INTO operations(operation_no,actor_type,actor_id,type,status) VALUES (%s,'staff',1,'undo','active')",
                (undo,),
            )
        with pytest.raises(errors.UniqueViolation):
            admin.execute(
                "INSERT INTO operation_reversals(original_operation_no,undo_operation_no) VALUES (%s,%s)",
                (original, undo),
            )
        # A historic N dual-write may already have a reversal row plus an undone original.
        admin.execute(
            "INSERT INTO operation_reversals(original_operation_no,undo_operation_no,external_impacts) VALUES (%s,%s,%s)",
            (legacy, undo, Jsonb(new_impact)),
        )
        for reference in (original, legacy):
            assert admin.execute(
                "SELECT status, version, external_impacts FROM operation_effective WHERE operation_no=%s",
                (reference,),
            ).fetchone() == ("undone", 2, old_impact + new_impact)
        assert admin.execute(
            "SELECT status, version, external_impacts FROM operations WHERE operation_no=%s",
            (original,),
        ).fetchone() == ("active", 1, old_impact)


def test_wo11_upgrade_legacy_rows_and_reject_downgrade(database, monkeypatch):
    from pathlib import Path

    from alembic.config import Config
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from alembic import command

    params = conninfo_to_dict(database)
    name = "wo11_upgrade_" + uuid4().hex
    root = Path(__file__).resolve().parents[1]
    with psycopg.connect(
        make_conninfo(database, dbname="postgres", user="postgres"), autocommit=True
    ) as server:
        server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            dsn = make_conninfo(database, dbname=name)
            with psycopg.connect(dsn, user="postgres", autocommit=True) as db:
                db.execute((root / "tools/bootstrap_db_roles.sql").read_text())
            monkeypatch.setenv(
                "ORFATE_DATABASE_URL",
                f"postgresql+psycopg://role_migrate@{params['host']}:{params['port']}/{name}",
            )
            config = Config(root / "alembic.ini")
            command.upgrade(config, "0032")
            with psycopg.connect(dsn, user="role_admin") as db:
                for status, version in (("active", 1), ("undone", 2)):
                    db.execute(
                        "INSERT INTO operations(operation_no,actor_type,actor_id,type,status,version,external_impacts) VALUES (%s,'staff',1,'fixture',%s,%s,%s)",
                        (uuid4().hex, status, version, Jsonb([{"kind": "fixture"}])),
                    )
                before = db.execute("SELECT * FROM operations ORDER BY id").fetchall()
            command.upgrade(config, "0033")
            with psycopg.connect(dsn, user="role_admin") as db:
                assert (
                    db.execute("SELECT * FROM operations ORDER BY id").fetchall()
                    == before
                )
                assert (
                    db.execute(
                        "SELECT * FROM operation_effective ORDER BY id"
                    ).fetchall()
                    == before
                )
            with pytest.raises(RuntimeError):
                command.downgrade(config, "0032")
            with psycopg.connect(dsn, user="role_migrate") as db:
                assert db.execute(
                    "SELECT version_num FROM alembic_version"
                ).fetchone() == ("0033",)
                assert (
                    db.execute("SELECT * FROM operations ORDER BY id").fetchall()
                    == before
                )
            command.upgrade(config, "0034")
            with psycopg.connect(dsn, user="role_admin") as db:
                assert (
                    db.execute("SELECT * FROM operations ORDER BY id").fetchall()
                    == before
                )
                assert (
                    db.execute(
                        "SELECT * FROM operation_effective ORDER BY id"
                    ).fetchall()
                    == before
                )
            with pytest.raises(RuntimeError):
                command.downgrade(config, "0033")
            with psycopg.connect(dsn, user="role_migrate") as db:
                assert db.execute(
                    "SELECT version_num FROM alembic_version"
                ).fetchone() == ("0034",)
                assert (
                    db.execute("SELECT * FROM operations ORDER BY id").fetchall()
                    == before
                )
        finally:
            server.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
            )


@pytest.mark.parametrize(
    "role",
    ["role_admin", "role_worker", "role_storefront", "role_intake", "role_readonly"],
)
def test_wo29_operations_mutation_and_row_lock_denied(database, role):
    with psycopg.connect(database, user=role, autocommit=True) as db:
        for statement in (
            "UPDATE operations SET status='undone'",
            "DELETE FROM operations",
            "TRUNCATE operations",
            "SELECT id FROM operations FOR UPDATE",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                db.execute(statement)


def test_wo29_migration_owner_guard(database):
    with psycopg.connect(database, user="role_migrate", autocommit=True) as db:
        for statement in (
            "UPDATE operations SET status='undone'",
            "DELETE FROM operations",
            "TRUNCATE operations CASCADE",
        ):
            with pytest.raises(errors.ObjectNotInPrerequisiteState):
                db.execute(statement)
