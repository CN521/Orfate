from datetime import timedelta

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from tools.preflight.report import identifiers, measured, result, timestamp

ELEMENTS = ("wood", "fire", "earth", "metal", "water")
APPROVALS = {
    "bulk_delete",
    "bulk_price_count",
    "bulk_price_change",
    "task_disable",
    "algorithm_update",
    "emergency_release",
}
ROLES = ("role_storefront", "role_admin", "role_intake", "role_worker", "role_readonly")
LEDGERS = (
    "change_history",
    "stock_movements",
    "points_ledger",
    "access_log",
    "operations",
)
TRACE_LEDGERS = (
    "trace_events",
    "trace_event_objects",
    "trace_event_documents",
    "operation_reversals",
)
BACKUP_TYPES = ("backup_status", "media_backup_status")
DB_CHECKS = (
    "configuration.database",
    "configuration.approvals",
    "catalog.composition",
    "catalog.element_coverage",
    "catalog.piece_batches",
    "catalog.piece_numbering",
    "security.database_roles",
    "backup.latest",
    "retention.orders",
)

ROLE_POLICY = """
    SELECT rolname,
           rolcanlogin AND NOT (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls)
             AND NOT has_schema_privilege(oid,'public','CREATE')
             AND NOT has_database_privilege(oid,current_database(),'CREATE')
             AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=pg_roles.oid) AS expected
    FROM pg_roles WHERE rolname=ANY(%s)
"""
VISIBILITY = """
    SELECT has_table_privilege('role_storefront','public.customers','SELECT') AND
           has_table_privilege('role_storefront','public.customers','INSERT') AND
           has_table_privilege('role_storefront','public.orders','UPDATE') AND
           has_table_privilege('role_admin','public.products','SELECT') AND
           has_table_privilege('role_admin','public.products','UPDATE') AND
           has_table_privilege('role_admin','public.settings','UPDATE') AS required
"""
STORE_DENIED = (
    "suppliers",
    "staff",
    "staff_permissions",
    "admin_credentials",
    "change_history",
    "access_log",
    "settings",
)
INTAKE_INSERT = (
    "swatches",
    "components",
    "materials",
    "media_files",
    "material_batch_color_links",
)
INTAKE_CONTROL = (
    "intake_batches",
    "intake_files",
    "intake_tokens",
    "operations",
    "change_history",
    "access_log",
    "trace_events",
    "trace_event_objects",
    "trace_event_documents",
    *INTAKE_INSERT,
)
APP_RECORDS = """
    SELECT c.oid,c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f')
"""


def one(db, sql, params=()):
    return next(iter(db.execute(sql, params).fetchone().values()))


def role_check(db):
    entries = db.execute(ROLE_POLICY, (list(ROLES),)).fetchall()
    errors = {row["rolname"] for row in entries if not row["expected"]}
    missing = set(ROLES) - {row["rolname"] for row in entries}
    if missing:
        return measured(
            "security.database_roles",
            len(errors | missing),
            references=identifiers(errors | missing),
        )
    if not one(db, VISIBILITY):
        errors.update(("role_storefront", "role_admin"))
    if one(
        db,
        """
        SELECT EXISTS (SELECT 1 FROM unnest(%s::text[]) AS t(name)
            WHERE has_any_column_privilege('role_storefront','public.'||name,'SELECT'))
        OR has_column_privilege('role_storefront','public.material_batches','unit_cost_minor','SELECT')
        OR has_column_privilege('role_storefront','public.product_batches','production_cost_minor','SELECT')
    """,
        (list(STORE_DENIED),),
    ):
        errors.add("role_storefront")
    if not one(
        db,
        """
        SELECT coalesce(d.setconfig,r.setconfig,ARRAY[]::text[]) @> ARRAY['statement_timeout=5s']
        FROM pg_roles p
        LEFT JOIN pg_db_role_setting d ON d.setrole=p.oid
            AND d.setdatabase=(SELECT oid FROM pg_database WHERE datname=current_database())
        LEFT JOIN pg_db_role_setting r ON r.setrole=p.oid AND r.setdatabase=0
        WHERE p.rolname='role_storefront'
    """,
    ):
        errors.add("role_storefront")

    if one(
        db,
        """
        SELECT EXISTS (SELECT 1 FROM unnest(%s::text[]) AS t(name)
            WHERE NOT has_table_privilege('role_intake','public.'||name,'INSERT'))
        OR NOT has_function_privilege('role_intake',
            'public.intake_add_piece_photo(bytea,text,text,bigint,bigint,timestamptz)','EXECUTE')
        OR EXISTS (SELECT 1 FROM unnest(ARRAY['customers','orders','order_items','staff','births']) AS t(name)
            WHERE has_any_column_privilege('role_intake','public.'||name,'SELECT'))
        OR EXISTS (SELECT 1 FROM ("""
        + APP_RECORDS
        + """) t
            WHERE NOT (relname=ANY(%s)) AND
                (has_any_column_privilege('role_intake',oid,'UPDATE,INSERT')
                 OR has_table_privilege('role_intake',oid,'DELETE,TRUNCATE')))
        OR EXISTS (SELECT 1 FROM unnest(%s::text[]) AS t(name)
            WHERE has_any_column_privilege('role_intake','public.'||name,'UPDATE')
                OR has_table_privilege('role_intake','public.'||name,'DELETE,TRUNCATE'))
    """,
        (list(INTAKE_INSERT), list(INTAKE_CONTROL), list(INTAKE_INSERT)),
    ):
        errors.add("role_intake")

    if one(
        db,
        """
        SELECT EXISTS (SELECT 1 FROM ("""
        + APP_RECORDS
        + """) t
            WHERE has_any_column_privilege('role_readonly',oid,'INSERT,UPDATE')
                OR has_table_privilege('role_readonly',oid,'DELETE,TRUNCATE,TRIGGER'))
        OR EXISTS (SELECT 1 FROM unnest(ARRAY['customers','staff','births','settings','access_log']) AS t(name)
            WHERE has_any_column_privilege('role_readonly','public.'||name,'SELECT'))
        OR has_column_privilege('role_readonly','public.orders','checkout_email_enc','SELECT')
    """,
    ):
        errors.add("role_readonly")

    installed_trace = {
        row["relname"]
        for row in db.execute(APP_RECORDS).fetchall()
        if row["relname"] in TRACE_LEDGERS
    }
    ledger_tables = (*LEDGERS, *sorted(installed_trace))
    missing_trace_tables = (
        len(set(TRACE_LEDGERS) - installed_trace) if installed_trace else 0
    )
    ledger_roles = db.execute(
        """
        SELECT DISTINCT r.name FROM unnest(%s::text[]) r(name),unnest(%s::text[]) t(name)
        WHERE has_any_column_privilege(r.name,'public.'||t.name,'UPDATE')
              OR has_table_privilege(r.name,'public.'||t.name,'DELETE,TRUNCATE,TRIGGER')
    """,
        (list(ROLES), list(ledger_tables)),
    ).fetchall()
    errors.update(row["name"] for row in ledger_roles)
    guards = one(
        db,
        """
        SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relname=ANY(%s)
          AND NOT t.tgisinternal AND t.tgenabled IN ('O','A')
          AND t.tgname=c.relname||'_append_only' AND t.tgtype & 58=58
          AND t.tgfoid='public.reject_ledger_change()'::regprocedure
    """,
        (list(ledger_tables),),
    )
    return measured(
        "security.database_roles",
        len(errors) + len(ledger_tables) - guards + missing_trace_tables,
        references=identifiers(errors),
        missing_ledger_guards=len(ledger_tables) - guards + missing_trace_tables,
    )


def database_checks(db, now):
    config = {
        row["setting_key"]: row
        for row in db.execute("SELECT * FROM preflight_settings")
    }
    # A missing emergency flag behaves as false in existing runtime code.
    deviations = [
        key
        for key in ("emergency_stop", "pieces.numbering")
        if not config.get(key, {}).get("matches_initial", key == "emergency_stop")
    ]
    yield measured("configuration.database", len(deviations), references=deviations)
    approvals = {
        row["check_name"]: row
        for row in db.execute("SELECT * FROM preflight_approvals")
    }
    deviations = [
        key
        for key in sorted(APPROVALS)
        if not approvals.get(key, {}).get("matches")
        or approvals[key]["active_rules"] != (2 if key.startswith("bulk_price_") else 1)
    ]
    yield measured("configuration.approvals", len(deviations), references=deviations)

    invalid = db.execute("""
        SELECT product_code, count(*) OVER () AS total FROM preflight_catalog
        WHERE NOT composition_ok ORDER BY product_code LIMIT 20
    """).fetchall()
    yield measured(
        "catalog.composition",
        invalid[0]["total"] if invalid else 0,
        references=identifiers(entry["product_code"] for entry in invalid),
    )
    counts = {
        row["dominant"]: row["total"]
        for row in db.execute("""
        SELECT dominant,count(*) AS total FROM preflight_catalog
        WHERE composition_ok AND dominant IS NOT NULL GROUP BY dominant
    """)
    }
    yield measured(
        "catalog.element_coverage",
        sum(not counts.get(name) for name in ELEMENTS),
        counts={name: counts.get(name, 0) for name in ELEMENTS},
    )

    broken = db.execute("""
        SELECT piece_no,count(*) OVER () AS total FROM preflight_pieces
        WHERE active AND NOT batch_ok ORDER BY piece_no LIMIT 20
    """).fetchall()
    yield measured(
        "catalog.piece_batches",
        broken[0]["total"] if broken else 0,
        references=identifiers(row["piece_no"] for row in broken),
    )
    bad_numbers = one(
        db, "SELECT count(*) FROM preflight_pieces WHERE number IS NULL OR number=0"
    )
    numbering = config.get("pieces.numbering", {}).get("numbering")
    if not numbering:
        yield result(
            "catalog.piece_numbering", "unverified", invalid_numbers=bad_numbers
        )
    else:
        series = db.execute("SELECT * FROM preflight_piece_series").fetchall()
        failures = []
        for row in series:
            label = row["series"]
            configured = label and (
                label.startswith(numbering["prefix"] + "-")
                if numbering["by_product"]
                else label == numbering["prefix"]
            )
            start = numbering["start_at"] if configured else row["first"]
            if not row["quantity"]:
                if not label or (configured and row["next_number"] not in (start, 1)):
                    failures.append(label)
            elif (
                row["next_number"] is None
                or row["first"] != start
                or row["last"] - start + 1 != row["unique_numbers"]
                or row["quantity"] != row["unique_numbers"]
                or row["next_number"] != row["last"] + 1
            ):
                failures.append(label)
        yield measured(
            "catalog.piece_numbering",
            len(failures) + bad_numbers,
            references=identifiers(failures),
            invalid_numbers=bad_numbers,
        )

    yield role_check(db)
    rows = {
        row["setting_key"]: row for row in db.execute("SELECT * FROM preflight_backups")
    }
    discrepant, missing = [], []
    for key in BACKUP_TYPES:
        if key not in rows:
            missing.append(key)
            continue
        last = timestamp(rows[key]["last_success_at"])
        if (
            rows[key]["status"] != "ok"
            or last is None
            or not now - timedelta(hours=26) <= last <= now
        ):
            discrepant.append(key)
    yield result(
        "backup.latest",
        "fail" if discrepant else "unverified" if missing else "pass",
        references=discrepant + missing,
    )

    orders = db.execute("""
        SELECT order_no,count(*) OVER () AS total FROM preflight_order_retention ORDER BY order_no LIMIT 20
    """).fetchall()
    yield measured(
        "retention.orders",
        orders[0]["total"] if orders else 0,
        references=identifiers(row["order_no"] for row in orders),
        registered_orders=one(db, "SELECT count(id) FROM orders"),
    )


def run_database(url, now, *, verify_replica=False):
    dsn = url.replace("postgresql+psycopg://", "postgresql://", 1)
    if verify_replica and conninfo_to_dict(dsn).get("sslmode") != "verify-full":
        return [
            result(check, "unverified", reason="verified_tls_required")
            for check in DB_CHECKS
        ]
    with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        db.execute("SET LOCAL statement_timeout='15s'")
        db.execute("SET LOCAL search_path=pg_catalog,public")
        if not one(
            db, "SELECT current_user='role_readonly' AND session_user='role_readonly'"
        ):
            return [
                result(check, "unverified", reason="reporting_role_required")
                for check in DB_CHECKS
            ]
        if verify_replica and not one(db, "SELECT pg_is_in_recovery()"):
            return [
                result(check, "unverified", reason="reporting_replica_required")
                for check in DB_CHECKS
            ]
        return list(database_checks(db, now))
