-- Two database users beside the owner, so that nobody works as the owner every day:
--   ndr_app     the running app: works with the records; cannot change the schema, create users or rewrite the audit log
--   ndr_backup  scripts/backup_db.py: reads everything, changes nothing
-- Run as the owner, after scripts/migrate.py (needs migration 0003 or later). Running it again is safe:
--   psql -v app_password="'<long random>'" -v backup_password="'<another one>'" -f scripts/db_roles.sql "<owner's URL>"
-- Then: DATABASE_URL of the app with user ndr_app and RUN_MIGRATIONS=false; PROD_DATABASE_URL in .env with user ndr_backup.
-- The owner's URL is then only needed for migrations, scripts/import_demo.py --remove and restores.
\set ON_ERROR_STOP on
BEGIN;
SELECT format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION', r)
FROM unnest(ARRAY['ndr_app', 'ndr_backup']) r WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) \gexec
ALTER ROLE ndr_app PASSWORD :app_password;
ALTER ROLE ndr_backup PASSWORD :backup_password;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO ndr_app, ndr_backup;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM ndr_app, ndr_backup;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM ndr_app, ndr_backup;

GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO ndr_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO ndr_app;
-- all that the app ever deletes: customers erased on request, old call logs and sessions, a TMS key that was refused
GRANT DELETE ON customers, api_logs, staff_sessions, tenants TO ndr_app;
REVOKE UPDATE ON audit_log FROM ndr_app;                 -- entries are added and read, nothing else
REVOKE INSERT, UPDATE ON alembic_version FROM ndr_app;
ALTER ROLE ndr_app SET statement_timeout = '60s';

GRANT SELECT ON ALL TABLES IN SCHEMA public TO ndr_backup;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO ndr_backup;
ALTER ROLE ndr_backup SET default_transaction_read_only = on;  -- a second lock: without rights it could not write anyway

-- tables that a later migration adds
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO ndr_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO ndr_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO ndr_backup;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON SEQUENCES TO ndr_backup;
COMMIT;
