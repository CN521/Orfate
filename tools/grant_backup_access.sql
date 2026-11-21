-- Run as role_migrate after the application tables exist.
BEGIN;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO role_backup;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO role_backup;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO role_backup;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON SEQUENCES TO role_backup;
GRANT SELECT, INSERT, UPDATE ON TABLE settings TO role_backup_report;
GRANT INSERT ON TABLE alerts TO role_backup_report;
COMMIT;
