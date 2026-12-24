import os
from pathlib import Path
import subprocess
import sys
import unittest

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.database import (
    TENANT_CLINIC_ID_KEY,
    _bind_tenant_on_begin,
    bind_session_tenant,
    clear_session_tenant,
    scoped_tenant_context,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeDialect:
    def __init__(self, name: str):
        self.name = name


class _FakeConnection:
    def __init__(self, dialect_name: str):
        self.dialect = _FakeDialect(dialect_name)
        self.calls: list[tuple[str, dict]] = []

    def execute(self, statement, params=None):
        self.calls.append((str(statement), dict(params or {})))


class _FakeSession:
    def __init__(self, info: dict):
        self.info = info


class Phase0BRuntimeRLSTests(unittest.TestCase):
    def test_bind_clear_and_scoped_tenant_context_on_sqlite(self):
        engine = create_engine("sqlite:///:memory:")
        Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = Session()
        try:
            with self.assertRaises(ValueError):
                bind_session_tenant(db, 0)
            with self.assertRaises(ValueError):
                bind_session_tenant(db, True)

            bind_session_tenant(db, 10)
            self.assertEqual(db.info[TENANT_CLINIC_ID_KEY], 10)

            with scoped_tenant_context(db, 25):
                self.assertEqual(db.info[TENANT_CLINIC_ID_KEY], 25)
                db.execute(text("SELECT 1"))

            self.assertEqual(db.info[TENANT_CLINIC_ID_KEY], 10)

            with self.assertRaises(RuntimeError):
                with scoped_tenant_context(db, 99):
                    self.assertEqual(db.info[TENANT_CLINIC_ID_KEY], 99)
                    raise RuntimeError("boom")

            self.assertEqual(db.info[TENANT_CLINIC_ID_KEY], 10)

            clear_session_tenant(db)
            self.assertNotIn(TENANT_CLINIC_ID_KEY, db.info)

            with scoped_tenant_context(db, 42):
                self.assertEqual(db.info[TENANT_CLINIC_ID_KEY], 42)
            self.assertNotIn(TENANT_CLINIC_ID_KEY, db.info)
        finally:
            db.close()
            engine.dispose()

    def test_after_begin_listener_rebinds_postgres_only(self):
        pg_conn = _FakeConnection("postgresql")
        sqlite_conn = _FakeConnection("sqlite")
        session = _FakeSession({TENANT_CLINIC_ID_KEY: 7})

        _bind_tenant_on_begin(session, None, pg_conn)
        _bind_tenant_on_begin(session, None, sqlite_conn)

        self.assertEqual(len(pg_conn.calls), 1)
        stmt, params = pg_conn.calls[0]
        self.assertIn("set_config('app.current_clinic_id', :clinic_id, true)", stmt)
        self.assertEqual(params, {"clinic_id": "7"})
        self.assertEqual(sqlite_conn.calls, [])

    def test_offline_postgres_ddl_includes_all_phase0b_security_definer_helpers(self):
        pg_env = os.environ.copy()
        pg_env["APP_ENV"] = "test"
        pg_env["DATABASE_URL"] = "postgresql+psycopg://offline_user:offline_pass@localhost:5432/gfi_offline"
        pg_env["GFI_INIT_DATABASE"] = "false"

        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
            cwd=REPO_ROOT,
            env=pg_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr + proc.stdout)
        sql = proc.stdout
        self.assertNotIn(";;", sql)
        for fn in (
            "public.rls_email_exists",
            "public.rls_clinic_license_exists",
            "public.rls_lookup_clinic_id_by_user_email",
            "public.rls_lookup_clinic_id_by_refresh_jti",
            "public.rls_lookup_active_clinic_id_by_mobile",
            "public.rls_lookup_clinic_id_by_user_id",
            "public.rls_insert_anonymous_security_audit",
            "public.rls_list_license_review_accounts",
            "public.rls_list_license_review_audit",
        ):
            self.assertIn(f"CREATE OR REPLACE FUNCTION {fn}", sql)
            self.assertIn(f"REVOKE ALL ON FUNCTION {fn}", sql)
            self.assertIn(f"GRANT EXECUTE ON FUNCTION {fn}", sql)
        self.assertIn("SET search_path = public, pg_temp", sql)
