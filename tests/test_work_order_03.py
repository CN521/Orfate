"""Tests for Work Order 03: migration 0031, admin customer/sales/settings APIs, and DELETE /proxy/v1/me."""

import importlib.util
from pathlib import Path

import psycopg
import pytest
from pydantic import ValidationError

from app.admin import app as admin_app
from app.admin.auth import SECURITY_ALERTS
from app.admin.customer_routes import _mask_birth
from app.admin.settings_routes import CONTROLLED_SETTINGS, _validate_value
from app.core.errors import ApiError
from app.storefront import app as storefront_app
from app.storefront.accounts import DeleteAccountInput

ROOT = Path(__file__).resolve().parents[1]


def _load_migration_0031():
    path = ROOT / "alembic" / "versions" / "0031_first_release_phase2_grants.py"
    spec = importlib.util.spec_from_file_location("m0031", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, path.read_text(encoding="utf-8")


def test_migration_0031_structure():
    module, sql = _load_migration_0031()
    assert module.revision == "0031"
    assert module.down_revision == "0030"
    assert "GRANT SELECT ON TABLE public.points_ledger" in sql
    assert "uq_points_ledger_historical_backfill" in sql
    assert "CREATE FUNCTION public.delete_customer_account" in sql
    assert "SECURITY DEFINER SET search_path = pg_catalog" in sql
    assert "REVOKE ALL ON FUNCTION public.delete_customer_account" in sql
    assert "DROP FUNCTION IF EXISTS public.delete_customer_account" in sql


def test_work_order_03_routes_registered():
    admin_paths = admin_app.openapi()["paths"]
    for path, method in (
        ("/admin/v1/customers", "get"),
        ("/admin/v1/customers/{customer_id}", "get"),
        (
            "/admin/v1/customers/{customer_id}/profiles/{profile_id}/birth-full",
            "post",
        ),
        ("/admin/v1/customers/{customer_id}/delete", "post"),
        ("/admin/v1/sales/orders", "get"),
        ("/admin/v1/system/settings", "get"),
        ("/admin/v1/system/settings/{setting_key}", "post"),
    ):
        assert path in admin_paths
        assert method in admin_paths[path]

    storefront_paths = storefront_app.openapi()["paths"]
    assert "/proxy/v1/me" in storefront_paths
    assert "delete" in storefront_paths["/proxy/v1/me"]


def test_sales_routes_has_zero_profit_or_margin_fields():
    source = (ROOT / "app" / "admin" / "sales_routes.py").read_text(encoding="utf-8")
    for forbidden in (
        "profit_minor",
        "gross_profit_minor",
        "gross_margin",
        "unit_cost_minor",
        "production_cost_minor",
    ):
        assert forbidden not in source


def test_settings_routes_queries_admin_change_audit_view():
    source = (ROOT / "app" / "admin" / "settings_routes.py").read_text(encoding="utf-8")
    assert "FROM admin_change_audit" in source
    assert "FROM change_history" not in source


def test_admin_assets_gzip_and_cache_headers_preserve_api_no_store():
    from starlette.testclient import TestClient

    client = TestClient(admin_app)
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"

    dist_assets = ROOT / "frontend" / "admin" / "dist" / "assets"
    if dist_assets.is_dir():
        js_file = next(dist_assets.glob("index-*.js"))
        res = client.get(f"/assets/{js_file.name}", headers={"Accept-Encoding": "gzip"})
        assert res.status_code == 200
        assert res.headers.get("content-encoding") == "gzip"
        assert res.headers.get("cache-control") == "public, max-age=31536000, immutable"
        assert "Accept-Encoding" in res.headers.get("vary", "")


def test_security_alerts_cover_sensitive_customer_actions():
    assert "sensitive_birth_view" in SECURITY_ALERTS
    assert "sensitive_customer_delete" in SECURITY_ALERTS


def test_mask_birth_never_exposes_full_year_or_time():
    assert _mask_birth("0612") == "****-06-12 **:**"
    assert (
        _mask_birth("0612", {"birth": {"year": 1992, "month": 6, "day": 12, "hour": 9}})
        == "19**-06-12 **:**"
    )
    assert _mask_birth(None) is None


def test_controlled_settings_allowlist_and_validation():
    for forbidden_key in (
        "emergency_stop",
        "backup_status",
        "media_backup_status",
        "locked_cooldown_minutes",
    ):
        assert forbidden_key not in CONTROLLED_SETTINGS

    assert CONTROLLED_SETTINGS["catalog.display_attribute_minimum"][
        "algorithm_sensitive"
    ]
    assert _validate_value(CONTROLLED_SETTINGS["order.payment_due_hours"], 12) == 12
    assert (
        _validate_value(
            CONTROLLED_SETTINGS["outreach.attributeless_new_piece_email"], True
        )
        is True
    )

    with pytest.raises(ApiError) as exc_bool_as_int:
        _validate_value(CONTROLLED_SETTINGS["order.payment_due_hours"], True)
    assert exc_bool_as_int.value.code == "validation_failed"

    with pytest.raises(ApiError) as exc_bounds:
        _validate_value(CONTROLLED_SETTINGS["order.payment_due_hours"], 999)
    assert exc_bounds.value.code == "validation_failed"

    with pytest.raises(ApiError) as exc_int_as_bool:
        _validate_value(
            CONTROLLED_SETTINGS["outreach.attributeless_new_piece_email"], 1
        )
    assert exc_int_as_bool.value.code == "validation_failed"


def test_delete_account_input_requires_explicit_true():
    assert DeleteAccountInput(confirm=True).confirm is True
    with pytest.raises(ValidationError):
        DeleteAccountInput(confirm=False)
    with pytest.raises(ValidationError):
        DeleteAccountInput(confirm=True, extra="nope")


def test_delete_customer_account_and_points_ledger_backfill_db(database):
    with psycopg.connect(database, user="role_admin", autocommit=True) as admin:
        cid = admin.execute(
            """
            INSERT INTO customers (
                orfate_customer_id, shopify_customer_id, display_name, handle, status
            ) VALUES ('cus_wo03_del', 'gid://shopify/Customer/999001', 'Alice', 'alice_wo03', 'active')
            RETURNING id
            """
        ).fetchone()[0]
        pid = admin.execute(
            """
            INSERT INTO profiles (
                profile_no, owner_customer_id, is_self, remark, source,
                reminder_birthday, reminder_change, birth_md
            ) VALUES ('prf_wo03_1', %s, true, 'Self', 'local', false, false, '0612')
            RETURNING id
            """,
            (cid,),
        ).fetchone()[0]
        admin.execute(
            """
            INSERT INTO births (profile_id, birth_enc, birth_fingerprint)
            VALUES (%s, %s, %s)
            """,
            (pid, b"secret-birth", b"fp-wo03"),
        )
        oid = admin.execute(
            """
            INSERT INTO orders (
                order_no, group_no, customer_id, type, status,
                subtotal_minor, shipping_minor, discount_minor, tax_minor, total_minor,
                currency, checkout_email_enc, shipping_address_enc
            ) VALUES (
                'OF-WO03-001', 'GRP-WO03-001', %s, 'normal', 'paid',
                4800, 800, 0, 0, 5600, 'USD', %s, %s
            ) RETURNING id
            """,
            (cid, b"enc-email", b"enc-addr"),
        ).fetchone()[0]

        # Historical points backfill deduplication on points_ledger
        admin.execute(
            """
            INSERT INTO points_ledger (customer_id, points_delta, reason, order_id)
            VALUES (%s, 56, 'historical_backfill', %s)
            """,
            (cid, oid),
        )
        with pytest.raises(psycopg.errors.UniqueViolation):
            admin.execute(
                """
                INSERT INTO points_ledger (customer_id, points_delta, reason, order_id)
                VALUES (%s, 56, 'historical_backfill', %s)
                """,
                (cid, oid),
            )

        # Delete customer via SECURITY DEFINER function
        retained = admin.execute(
            "SELECT public.delete_customer_account(%s, 'customer', NULL, 'self_delete')",
            (cid,),
        ).fetchone()[0]
        assert retained == 1

        # Verify zero PII left and order retained anonymized
        cust_after = admin.execute(
            "SELECT status, deleted_at IS NOT NULL, display_name, handle, shopify_customer_id FROM customers WHERE id=%s",
            (cid,),
        ).fetchone()
        assert cust_after == ("deleted", True, None, None, None)
        assert (
            admin.execute(
                "SELECT count(*) FROM births WHERE profile_id=%s", (pid,)
            ).fetchone()[0]
            == 0
        )
        assert (
            admin.execute(
                "SELECT count(*) FROM profiles WHERE owner_customer_id=%s", (cid,)
            ).fetchone()[0]
            == 0
        )
        order_after = admin.execute(
            "SELECT total_minor, checkout_email_enc, shipping_address_enc FROM orders WHERE id=%s",
            (oid,),
        ).fetchone()
        assert order_after == (5600, None, None)

        # Second delete call returns -1 (not found / already deleted)
        assert (
            admin.execute(
                "SELECT public.delete_customer_account(%s, 'customer', NULL, 'self_delete')",
                (cid,),
            ).fetchone()[0]
            == -1
        )
