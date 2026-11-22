from psycopg import sql

from app.admin.auth import SECURITY_ALERTS
from app.admin.search_keys import classify
from app.admin_system.approval_policy import LOCKED, Request, Rule, can_approve
from app.admin_system.approvals import FREEZE, PENDING_TTL, UNFREEZE
from app.core.errors import ApiError
from app.library.stock import low_stock, spot_check_due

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
    FROM operations
"""


def permissions(connection, user):
    rows = connection.execute(
        """
        SELECT permission_key FROM staff_permissions
        WHERE staff_id=%s AND deleted_at IS NULL AND effective_at <= CURRENT_TIMESTAMP
        """,
        (user["id"],),
    )
    return {row["permission_key"] for row in rows}


def allowed(user, granted, module, *, write=False):
    key = f"module.{module}"
    return (
        user["level"] == "super_admin"
        or f"{key}:write" in granted
        or (not write and f"{key}:read" in granted)
    )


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
    return (
        row["status"] == "active"
        and row["has_snapshot"]
        and not row["type"].startswith(
            (
                "approval.",
                "staff.",
                "permission.",
                "shopify.",
                "catalog.price",
                "catalog.publication",
                "inventory.",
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
            WHERE actor_type='staff' AND actor_id=%s AND created_at>=CURRENT_TIMESTAMP-INTERVAL '30 days'
            ORDER BY COALESCE(batch_no, operation_no), created_at DESC
            """,
            (user["id"],),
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
            "SELECT orfate_customer_id FROM customers WHERE {}=%s AND deleted_at IS NULL"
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
        owner = (user["id"],)
        row = connection.execute(
            OPERATIONS
            + """
            WHERE operation_no=%s AND actor_type='staff' AND actor_id=%s
              AND created_at>=CURRENT_TIMESTAMP-INTERVAL '30 days'
            """,
            (operation_no, *owner),
        ).fetchone()
        if row is None:
            raise ApiError("not_found")
        rows = [row]
        if row["batch_no"]:
            rows = connection.execute(
                OPERATIONS + " WHERE batch_no=%s", (row["batch_no"],)
            ).fetchall()
        if any(
            (item["actor_type"], item["actor_id"]) != ("staff", user["id"])
            for item in rows
        ):
            raise ApiError("forbidden")
        changes = connection.execute(
            """
            SELECT table_name, record_id, field_name, old_value, new_value
            FROM admin_operation_history WHERE operation_no = ANY(%s)
            ORDER BY occurred_at DESC, id DESC LIMIT 200
            """,
            ([item["operation_no"] for item in rows],),
        ).fetchall()
        reversible = all(_reversible(item) for item in rows)
        if reversible and any(item["type"].startswith("composition.") for item in rows):
            reversible = allowed(
                user, permissions(connection, user), "composition", write=True
            )
        conflicts = []
        if service is not None and reversible:
            conflicts = service.undo_conflicts([item["operation_no"] for item in rows])
        return {
            "batch_no": row["batch_no"],
            "operation_no": row["operation_no"],
            "reversible": reversible and not conflicts,
            "external_impacts": [
                impact for item in rows for impact in item["external_impacts"] or []
            ],
            "changes": changes,
            "conflicts": conflicts,
        }
