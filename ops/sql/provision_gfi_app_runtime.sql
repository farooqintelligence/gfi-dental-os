-- GFI Dental OS: idempotent least-privilege runtime role setup (PostgreSQL 17 / Supabase).
-- Run as the migration owner (`postgres`) strictly outside application request paths.
-- Never commit real credentials here; set the login password out-of-band via Vault / psql prompt.

-- 1. Verify role exists with strict least-privilege flags (Supabase `postgres` is non-superuser,
--    so we assert attributes instead of running superuser-only ALTER ROLE ... NOSUPERUSER).
DO $$
DECLARE
    r record;
BEGIN
    SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolreplication
    INTO r
    FROM pg_roles
    WHERE rolname = 'gfi_app_runtime';

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Create role gfi_app_runtime with LOGIN NOBYPASSRLS and an out-of-band password before running grants.';
    END IF;

    IF NOT r.rolcanlogin THEN
        RAISE EXCEPTION 'Role gfi_app_runtime must have LOGIN enabled.';
    END IF;

    IF r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls OR r.rolreplication THEN
        RAISE EXCEPTION 'Role gfi_app_runtime has elevated attributes (super=%, createdb=%, createrole=%, bypassrls=%, repl=%).',
            r.rolsuper, r.rolcreatedb, r.rolcreaterole, r.rolbypassrls, r.rolreplication;
    END IF;
END
$$;

-- 2. Schema privilege (USAGE only; never CREATE)
GRANT USAGE ON SCHEMA public TO gfi_app_runtime;
DO $$
BEGIN
    IF has_schema_privilege('gfi_app_runtime', 'public', 'CREATE') THEN
        EXECUTE 'REVOKE CREATE ON SCHEMA public FROM gfi_app_runtime';
    END IF;
END
$$;

-- 3. Explicit SIUD grants on all public base tables EXCEPT alembic_version
DO $$
DECLARE
    tbl record;
BEGIN
    FOR tbl IN
        SELECT tablename
        FROM pg_tables
        WHERE schemaname = 'public'
          AND tablename <> 'alembic_version'
    LOOP
        EXECUTE format(
            'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.%I TO gfi_app_runtime',
            tbl.tablename
        );
    END LOOP;
END
$$;

REVOKE ALL ON TABLE public.alembic_version FROM gfi_app_runtime;

-- 4. Sequence grants (USAGE, SELECT)
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO gfi_app_runtime;

-- 5. Default privileges so future Alembic migrations created by `postgres` stay accessible
--    to gfi_app_runtime without manual grant sweeps.
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO gfi_app_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO gfi_app_runtime;

-- Optional hardening (uncomment ONLY if Supabase PostgREST / Data API is unused by clients):
-- ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
--     REVOKE ALL ON TABLES FROM anon, authenticated;
-- ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
--     REVOKE ALL ON SEQUENCES FROM anon, authenticated;
-- ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
--     REVOKE EXECUTE ON FUNCTIONS FROM anon, authenticated;
