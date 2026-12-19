import psycopg
import pytest
from psycopg import errors


def test_initial_schema(database):
    with psycopg.connect(database, user="postgres") as connection:
        assert connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone() == ("0034",)
        rows = connection.execute(
            """
            SELECT t.table_name, count(*) FILTER (
                WHERE c.column_name IN ('id', 'created_at', 'updated_at', 'version')
            )
            FROM information_schema.tables t
            JOIN information_schema.columns c USING (table_schema, table_name)
            WHERE t.table_schema = 'public' AND t.table_name <> 'alembic_version'
              AND t.table_type = 'BASE TABLE'
              AND t.table_name NOT IN (
                'admin_credentials', 'admin_passkeys', 'admin_devices',
                'admin_sessions', 'admin_challenges',
                'intake_tokens', 'intake_batches', 'intake_files',
                'shopify_write_batches', 'shopify_outbox', 'shopify_managed_values',
                'shopify_drift', 'shopify_mirror_inventory', 'shopify_mirror_discounts', 'shopify_sync_runs',
                'inventory_actions', 'piece_number_counters', 'customer_profile_requests',
                'reading_requests', 'ai_call_logs', 'ai_copy_versions', 'storefront_restock_requests',
                'checkout_quotes', 'checkout_reservations', 'shipment_picks', 'issued_piece_codes',
                'holding_claim_notices', 'aftersale_events', 'aftersale_evidence',
                'outreach_contacts', 'element_reminders', 'klaviyo_unsubscribe_receipts',
                'shopify_checkout_drafts', 'shopify_refund_requests', 'shopify_fulfillment_dispatches',
                'trace_events', 'trace_event_objects', 'trace_event_documents', 'operation_reversals'
              )
            GROUP BY t.table_name
            """
        ).fetchall()
        assert len(rows) == 81
        assert all(total == 4 for _, total in rows)
        assert connection.execute(
            """
            SELECT DISTINCT data_type FROM information_schema.columns
            WHERE table_schema = 'public' AND column_name LIKE %s
            """,
            (r"%\_enc",),
        ).fetchall() == [("bytea",)]
        assert connection.execute(
            """
            SELECT count(*) FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'product_compositions'
              AND numeric_precision = 5 AND numeric_scale = 2
            """
        ).fetchone() == (5,)


def test_roles_are_least_privilege(database):
    with psycopg.connect(
        database, user="role_storefront", autocommit=True
    ) as storefront:
        assert storefront.execute("SHOW statement_timeout").fetchone() == ("5s",)
        storefront.execute("SELECT id FROM customers")
        storefront.execute("SELECT public_settings FROM promo_rules")
        storefront.execute("SELECT points_delta FROM points_ledger")
        for statement in (
            "SELECT unit_cost_minor FROM material_batches",
            "SELECT production_cost_minor FROM product_batches",
            "SELECT name FROM suppliers",
            "SELECT id FROM staff",
            "SELECT password_hash FROM admin_credentials",
            "SELECT email_enc FROM outreach_contacts",
            "SELECT id FROM change_history",
            "SELECT id FROM access_log",
            "SELECT value FROM settings",
            "SELECT rule_config FROM promo_rules",
            "CREATE TABLE denied_ddl (id integer)",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                storefront.execute(statement)

    with psycopg.connect(database, user="role_intake", autocommit=True) as intake:
        intake.execute(
            "INSERT INTO swatches (swatch_no, samples_xyz, composition) "
            "VALUES ('intake-test', '[]', '{}')"
        )
        for statement in (
            "SELECT id FROM customers",
            "SELECT id FROM pieces",
            "SELECT id FROM piece_photos",
            "INSERT INTO piece_photos(piece_id,file_id,taken_at) VALUES (1,1,now())",
            "SELECT id FROM orders",
            "UPDATE swatches SET input_levels = '{}'",
            "DELETE FROM swatches",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                intake.execute(statement)

    with psycopg.connect(database, user="role_readonly", autocommit=True) as readonly:
        readonly.execute("SELECT total_minor FROM orders")
        readonly.execute("SELECT points_delta FROM points_ledger")
        for statement in (
            "SELECT checkout_email_hash FROM orders",
            "SELECT birth_enc FROM births",
            "SELECT email_enc FROM customers",
            "UPDATE orders SET total_minor = 0",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                readonly.execute(statement)


@pytest.mark.parametrize(
    "table",
    ["change_history", "stock_movements", "points_ledger", "access_log", "operations"],
)
def test_append_only_for_app_accounts_and_owner(database, table):
    with psycopg.connect(database, user="role_admin", autocommit=True) as admin:
        assert admin.execute(
            "SELECT has_table_privilege(current_user, %s, 'INSERT')",
            (table,),
        ).fetchone() == (True,)
        with pytest.raises(errors.InsufficientPrivilege):
            admin.execute(
                psycopg.sql.SQL("DELETE FROM {}").format(psycopg.sql.Identifier(table))
            )

    with psycopg.connect(database, user="role_migrate", autocommit=True) as owner:
        for statement in (
            "UPDATE {} SET version = 2",
            "DELETE FROM {}",
            "TRUNCATE {} CASCADE",
        ):
            with pytest.raises(errors.ObjectNotInPrerequisiteState):
                owner.execute(
                    psycopg.sql.SQL(statement).format(psycopg.sql.Identifier(table))
                )


def test_swatch_measurements_are_immutable(database):
    with psycopg.connect(database, user="role_intake", autocommit=True) as intake:
        intake.execute(
            "INSERT INTO swatches (swatch_no, samples_xyz, composition) "
            "VALUES ('immutable-test', '[]', '{}')"
        )
    with psycopg.connect(database, user="role_admin", autocommit=True) as admin:
        with pytest.raises(errors.InsufficientPrivilege):
            admin.execute(
                "INSERT INTO swatches (swatch_no,samples_xyz,composition) VALUES ('admin-test', '[]', '{}')"
            )
        swatch_id = admin.execute(
            "SELECT id FROM swatches WHERE swatch_no='immutable-test'"
        ).fetchone()[0]
        with pytest.raises(errors.ObjectNotInPrerequisiteState):
            admin.execute(
                "UPDATE swatches SET samples_xyz = '[1]' WHERE id = %s", (swatch_id,)
            )
        archived = admin.execute(
            """
            UPDATE swatches
            SET deleted_at = now(), deleted_by = 1, updated_at = now(), version = version + 1
            WHERE id = %s RETURNING version
            """,
            (swatch_id,),
        )
        assert archived.fetchone() == (2,)


def test_only_one_active_holding_per_piece(database):
    with psycopg.connect(database, user="role_admin", autocommit=True) as admin:
        customer = admin.execute(
            "INSERT INTO customers (orfate_customer_id, status) VALUES ('c-test', 'active') RETURNING id"
        ).fetchone()[0]
        product = admin.execute(
            "INSERT INTO products (product_code, attributeless, published) "
            "VALUES ('p-test', true, false) RETURNING id"
        ).fetchone()[0]
        batch = admin.execute(
            "INSERT INTO product_batches (batch_no, product_id, quantity, stocked_at) "
            "VALUES ('b-test', %s, 1, now()) RETURNING id",
            (product,),
        ).fetchone()[0]
        piece = admin.execute(
            "INSERT INTO pieces (piece_no, product_id, product_batch_id, status) "
            "VALUES ('piece-test', %s, %s, 'available') RETURNING id",
            (product, batch),
        ).fetchone()[0]
        insert = (
            "INSERT INTO holdings (piece_id, owner_customer_id, source, started_at) "
            "VALUES (%s, %s, 'purchase', now())"
        )
        admin.execute(insert, (piece, customer))
        with pytest.raises(errors.UniqueViolation):
            admin.execute(insert, (piece, customer))
        admin.execute(
            "UPDATE holdings SET ended_at = now() WHERE piece_id = %s", (piece,)
        )
        admin.execute(insert, (piece, customer))
