-- Run once per deployment database with a database owner that can create roles.
-- Role authentication is provisioned separately. This file contains no passwords.
BEGIN;

DO $$
DECLARE
    account text;
BEGIN
    FOREACH account IN ARRAY ARRAY[
        'role_storefront', 'role_admin', 'role_intake',
        'role_worker', 'role_migrate', 'role_readonly'
    ] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = account) THEN
            EXECUTE format(
                'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',
                account
            );
        END IF;
        IF EXISTS (
            SELECT 1 FROM pg_roles
            WHERE rolname = account
              AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
        ) THEN
            RAISE EXCEPTION 'Role % has unexpected elevated privileges', account;
        END IF;
    END LOOP;
    EXECUTE format(
        'ALTER ROLE role_storefront IN DATABASE %I SET statement_timeout = ''5s''',
        current_database()
    );
END
$$;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO role_migrate;
GRANT USAGE ON SCHEMA public TO role_storefront, role_admin, role_intake, role_worker, role_readonly;
COMMIT;
