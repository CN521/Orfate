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
            "0033",
        )
        assert owner.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgrelid = 'operations'::regclass AND tgname = 'operations_append_only'"
        ).fetchone() == (0,)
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
            ).fetchone() == (role in {"role_admin", "role_worker"},)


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
                "INSERT INTO operations(operation_no,actor_type,actor_id,type,status,external_impacts) VALUES (%s,'staff',1,'fixture','active',%s)",
                (reference, Jsonb(old_impact)),
            )
        # The 0032 application still uses this path. 0033 must allow it.
        admin.execute(
            "UPDATE operations SET status='undone', version=version+1, external_impacts=external_impacts || %s WHERE operation_no=%s",
            (Jsonb(new_impact), legacy),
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
        for reference in (original, legacy):
            assert admin.execute(
                "SELECT status, version, external_impacts FROM operation_effective WHERE operation_no=%s",
                (reference,),
            ).fetchone() == ("undone", 2, old_impact + new_impact)
        assert admin.execute(
            "SELECT status, version, external_impacts FROM operations WHERE operation_no=%s",
            (original,),
        ).fetchone() == ("active", 1, old_impact)
