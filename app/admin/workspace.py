from psycopg import sql

from app.admin.auth import SECURITY_ALERTS
from app.admin.search_keys import classify
from app.admin_system.approval_policy import LOCKED, Request, Rule, can_approve
from app.admin_system.approvals import FREEZE, PENDING_TTL, UNFREEZE
from app.core.emergency import STOP_KEY
from app.core.errors import ApiError
from app.core.service import undoable_kind
from app.core.trace import append_event
from app.library.stock import low_stock, spot_check_due
from app.shopify.reversal import (
    ReversalConflict,
    linked_scope,
    retained_record,
    source_impacts,
)

MODULES = (
    "procurement",
    "library",
    "composition",
    "products",
    "inventory",
    "custom_design",
    "custom_orders",
    "orders",
    "pieces",
    "aftersales",
    "customers",
    "merch_rules",
    "promotions",
    "outreach",
    "membership",
    "support",
    "analytics",
    "system",
)

# Exact public identifiers only. The response never includes full records.
SEARCH_FIELDS = (
    ("orders", "orders", "order_no"),
    ("orders", "orders", "group_no"),
    ("pieces", "pieces", "piece_no"),
    ("products", "products", "product_code"),
    ("products", "variants", "sku"),
    ("customers", "customers", "orfate_customer_id"),
    ("customers", "customers", "handle"),
    ("library", "components", "component_no"),
    ("library", "swatches", "swatch_no"),
    ("procurement", "purchase_orders", "purchase_order_no"),
    ("aftersales", "aftersales", "aftersale_no"),
    ("custom_orders", "custom_orders", "custom_order_no"),
    ("inventory", "product_batches", "batch_no"),
)

OPERATIONS = """
    SELECT operation_no, batch_no, type, created_at, status,
           before_snapshot IS NOT NULL AS has_snapshot, external_impacts, actor_type, actor_id
    FROM operation_effective
"""


SUPER_ADMIN_OPERATIONAL_FIELDS = frozenset(
    {"field.supplier", "field.cost", "field.margin"}
)


def permissions(connection, user):
    rows = connection.execute(
        """
        SELECT permission_key FROM staff_permissions
        WHERE staff_id=%s AND deleted_at IS NULL AND effective_at <= CURRENT_TIMESTAMP
        """,
        (user["id"],),
    )
    granted = {row["permission_key"] for row in rows}
    if user.get("level") == "super_admin":
        granted |= SUPER_ADMIN_OPERATIONAL_FIELDS
    return granted


def allowed(user, granted, module, *, write=False):
    key = f"module.{module}"
    return (
        user["level"] == "super_admin"
        or f"{key}:write" in granted
        or (not write and f"{key}:read" in granted)
    )


def write_access(db, user, module):
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (STOP_KEY,))
    if db.execute(
        """
        SELECT 1 FROM settings WHERE setting_key=%s AND deleted_at IS NULL
            AND value IS DISTINCT FROM 'false'::jsonb
        """,
        (STOP_KEY,),
    ).fetchone():
        raise ApiError("service_paused")
    if not db.execute(
        "SELECT 1 FROM staff WHERE id=%s AND version=%s AND status='active' AND deleted_at IS NULL FOR SHARE",
        (user["id"], user["version"]),
    ).fetchone():
        raise ApiError("login_required")
    grants = permissions(db, user)
    if not allowed(user, grants, module, write=True):
        raise ApiError("forbidden")
    return grants


def can_stop(user, granted):
    return user["level"] == "super_admin" or (
        user["level"] == "admin" and "system.emergency_stop" in granted
    )


def _approvals(connection, user, granted, now):
    rows = connection.execute(
        """
        SELECT a.id, a.operation_key, a.applicant_id, a.target_type, a.target_id,
               a.created_at, a.details, applicant.supervisor_id, applicant.level
        FROM approvals a JOIN staff applicant ON applicant.id=a.applicant_id
        WHERE a.status='pending' AND a.deleted_at IS NULL AND a.applicant_id<>%s
          AND a.created_at>%s AND applicant.deleted_at IS NULL AND applicant.status='active'
        ORDER BY a.created_at
        """,
        (user["id"], now - PENDING_TTL),
    )
    result = []
    for row in rows:
        try:
            rule = Rule(**row["details"]["rule"])
            request = Request(**row["details"]["request"])
        except (KeyError, TypeError, ValueError):
            continue
        operation = row["operation_key"]
        if operation in LOCKED and row["level"] != "super_admin":
            continue
        if operation in {FREEZE, UNFREEZE} and row["target_id"] == user["id"]:
            continue
        if can_approve(
            rule,
            request,
            reviewer_id=user["id"],
            reviewer_is_super=user["level"] == "super_admin",
            reviewer_roles={user["level"]},
            is_supervisor=row["supervisor_id"] == user["id"],
            can_edit_module=any(
                table == row["target_type"]
                and allowed(user, granted, module, write=True)
                for module, table, _ in SEARCH_FIELDS
            ),
        ):
            result.append(
                {key: row[key] for key in ("id", "operation_key", "created_at")}
            )
    return result


def _reversible(row):
    return row["status"] == "active" and row["has_snapshot"] and undoable_kind(row)


def dashboard(auth, user):
    with auth.connect() as connection:
        granted = permissions(connection, user)
        modules = [module for module in MODULES if allowed(user, granted, module)]
        settings = {
            row["setting_key"]: row["value"]
            for row in connection.execute(
                """
                SELECT setting_key, value FROM settings
                WHERE setting_key = ANY(%s) AND deleted_at IS NULL
                """,
                (
                    ["emergency_stop", "backup_status", "media_backup_status"]
                    if "system" in modules
                    else ["emergency_stop"],
                ),
            )
        }
        alerts = []
        if "system" in modules:
            alerts = connection.execute(
                """
                SELECT id, type, severity, content, created_at FROM alerts
                WHERE status='open' AND deleted_at IS NULL AND (%s OR NOT type=ANY(%s))
                ORDER BY
                  CASE severity WHEN 'urgent' THEN 0 WHEN 'important' THEN 1 ELSE 2 END,
                  created_at DESC
                """,
                (user["level"] == "super_admin", list(SECURITY_ALERTS)),
            ).fetchall()
        operations = connection.execute(
            """
            SELECT DISTINCT ON (COALESCE(batch_no, operation_no)) *
            FROM ("""
            + OPERATIONS
            + """) AS recent
            WHERE created_at>=CURRENT_TIMESTAMP-INTERVAL '30 days'
              AND ((actor_type='staff' AND actor_id=%s) OR (
                %s AND type IN ('approval.execute','approval.confirm','approval.expedite')
                AND EXISTS (
                  SELECT 1 FROM jsonb_array_elements(COALESCE(recent.external_impacts,'[]')) i
                  JOIN approvals a ON i->>'batch_key'='catalog-approval-' || a.id::text
                  WHERE i->>'kind'='shopify_catalog_write' AND a.applicant_id=%s
                )
              ))
            ORDER BY COALESCE(batch_no, operation_no), created_at DESC
            """,
            (user["id"], allowed(user, granted, "products", write=True), user["id"]),
        ).fetchall()
        operations.sort(key=lambda row: row["created_at"], reverse=True)
        return {
            "modules": modules,
            "composition_pending_count": connection.execute("""
                SELECT count(*) AS pending FROM products
                WHERE deleted_at IS NULL AND NOT attributeless AND composition_id IS NULL
            """).fetchone()["pending"]
            if "composition" in modules
            else 0,
            "can_issue_intake": user["level"] == "super_admin"
            or "intake.submit" in granted,
            "low_stock": low_stock(connection) if "library" in modules else [],
            "spot_check_due": spot_check_due(connection)
            if "library" in modules
            else [],
            "can_manage_accounts": user["level"] == "super_admin"
            or bool(granted & {"system.accounts:read", "system.accounts:write"}),
            "can_edit_accounts": user["level"] == "super_admin"
            or "system.accounts:write" in granted,
            "can_stop": can_stop(user, granted),
            "can_resolve_alert": allowed(user, granted, "system", write=True),
            "stopped": bool(settings.pop("emergency_stop", False)),
            "backups": {
                key: {
                    field: value.get(field)
                    for field in ("status", "last_success_at", "bytes", "objects")
                }
                for key, value in settings.items()
                if isinstance(value, dict)
            },
            "alerts": alerts,
            "approvals": _approvals(connection, user, granted, auth.clock()),
            "operations": [
                {
                    key: row[key]
                    for key in (
                        "operation_no",
                        "batch_no",
                        "type",
                        "created_at",
                        "status",
                    )
                }
                | {"reversible": _reversible(row)}
                for row in operations
            ],
        }


def _sensitive_search(connection, user, granted, kind, term, lookup):
    if kind in {"piece_code", "invalid_piece_code"}:
        if not allowed(user, granted, "pieces"):
            return []
        valid = False
        if kind == "piece_code":
            valid = connection.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM piece_cards c JOIN pieces p ON p.id=c.piece_id
                    WHERE code_hash=%s AND c.status='active' AND p.current_card_id=c.id
                      AND c.deleted_at IS NULL AND p.deleted_at IS NULL
                ) AS valid
                """,
                (lookup().digest(kind, term),),
            ).fetchone()["valid"]
        return [{"module": "pieces", "kind": "piece_code", "valid": valid}]

    if "field.contact" not in granted or not allowed(user, granted, "customers"):
        return []
    matches = connection.execute(
        sql.SQL(
            "SELECT id,orfate_customer_id FROM customers WHERE {}=%s AND deleted_at IS NULL"
        ).format(sql.Identifier(f"{kind}_hash")),
        (lookup().digest(kind, term),),
    ).fetchall()
    identifiers = [record["orfate_customer_id"] for record in matches]
    connection.execute(
        """
        INSERT INTO access_log (staff_id, accessed_at, action, object_ref)
        VALUES (%s, CURRENT_TIMESTAMP, 'customer.contact.search', %s)
        """,
        (user["id"], ", ".join(identifiers) or None),
    )
    append_event(
        connection,
        "staff",
        user["id"],
        "customer.contact.search",
        objects=[("customers", row["id"], None, None) for row in matches],
    )
    return [
        {"module": "customers", "kind": kind, "reference": item} for item in identifiers
    ]


def search(auth, user, term, lookup):
    if not term:
        return []
    with auth.connect() as connection:
        granted = permissions(connection, user)
        kind, normalized = classify(term)
        if kind is not None:
            return _sensitive_search(
                connection, user, granted, kind, normalized, lookup
            )
        results = []
        for module, table, column in SEARCH_FIELDS:
            if not allowed(user, granted, module):
                continue
            rows = connection.execute(
                sql.SQL(
                    "SELECT {column} AS reference FROM {table} "
                    "WHERE {column}=%s AND deleted_at IS NULL LIMIT 10"
                ).format(column=sql.Identifier(column), table=sql.Identifier(table)),
                (term,),
            )
            results.extend(
                {"module": module, "kind": column, "reference": row["reference"]}
                for row in rows
            )
        return results


def operation_preview(auth, user, operation_no, service=None):
    with auth.connect() as connection:
        row = connection.execute(
            OPERATIONS
            + """
            WHERE operation_no=%s AND created_at>=CURRENT_TIMESTAMP-INTERVAL '30 days'
            """,
            (operation_no,),
        ).fetchone()
        if row is None:
            raise ApiError("not_found")
        rows = [row]
        if row["batch_no"]:
            rows = connection.execute(
                OPERATIONS + " WHERE batch_no=%s", (row["batch_no"],)
            ).fetchall()
        granted = permissions(connection, user)
        for item in rows:
            scope = linked_scope(item)
            own = (item["actor_type"], item["actor_id"]) == ("staff", user["id"])
            if not own and not (scope and allowed(user, granted, scope, write=True)):
                raise ApiError("not_found")
        changes = connection.execute(
            """
            SELECT operation_no, table_name, record_id, field_name, old_value, new_value
            FROM admin_operation_history WHERE operation_no = ANY(%s)
            ORDER BY occurred_at DESC, id DESC LIMIT 200
            """,
            ([item["operation_no"] for item in rows],),
        ).fetchall()
        by_number = {item["operation_no"]: item for item in rows}
        changes = [
            change
            for change in changes
            if not retained_record(
                by_number[change.pop("operation_no")], change["table_name"]
            )
        ]
        reversible = all(_reversible(item) for item in rows)
        reversible = reversible and all(
            not (scope := linked_scope(item))
            or allowed(user, granted, scope, write=True)
            for item in rows
        )
        if reversible and any(item["type"].startswith("composition.") for item in rows):
            reversible = allowed(user, granted, "composition", write=True)
        conflicts = []
        shopify = []
        blocked = None
        sync = []
        if service is not None and reversible:
            numbers = [item["operation_no"] for item in rows]
            conflicts = service.undo_conflicts(numbers)
            if not conflicts and any(linked_scope(item) for item in rows):
                try:
                    shopify = [
                        {
                            "action": action,
                            "target": payload["target"],
                            "value": payload["value"],
                        }
                        for action, payload in service.undo_shopify_plan(numbers)
                    ]
                except ReversalConflict as error:
                    blocked = str(error)
        keys = [
            impact["batch_key"]
            for item in rows
            for impact in item["external_impacts"] or []
            if impact.get("kind") == "shopify_reversal"
        ]
        if keys:
            sync = connection.execute(
                """
                SELECT b.batch_key,b.status AS batch_status,o.status,o.failure FROM shopify_write_batches b
                JOIN shopify_outbox o USING(batch_key) WHERE b.batch_key=ANY(%s)
                ORDER BY o.position
            """,
                (keys,),
            ).fetchall()
        return {
            "batch_no": row["batch_no"],
            "operation_no": row["operation_no"],
            "reversible": reversible and not conflicts and not blocked,
            "external_impacts": [
                impact
                for item in rows
                for impact in item["external_impacts"] or []
                if (not linked_scope(item) or impact not in source_impacts(item))
                and impact.get("kind") != "shopify_reversal"
            ],
            "shopify_reversal": shopify,
            "shopify_sync": sync,
            "undo_blocked": blocked,
            "changes": changes,
            "conflicts": conflicts,
        }
