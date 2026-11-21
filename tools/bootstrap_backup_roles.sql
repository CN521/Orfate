-- Run after the application migration, using the database owner.
-- Authentication is assigned separately. Database encryption keys stay outside this task.
BEGIN;
DO $$
DECLARE
    account text;
BEGIN
    FOREACH account IN ARRAY ARRAY['role_backup', 'role_backup_report'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = account) THEN
            EXECUTE format(
                'CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS',
                account
            );
        END IF;
        IF EXISTS (
            SELECT 1 FROM pg_roles WHERE rolname = account
            AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
        ) THEN
            RAISE EXCEPTION 'Unexpected elevated backup role: %', account;
        END IF;
    END LOOP;
END;
$$;
GRANT USAGE ON SCHEMA public TO role_backup, role_backup_report;
COMMIT;
