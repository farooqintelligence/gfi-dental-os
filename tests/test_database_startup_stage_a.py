import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


repository_root = Path(__file__).resolve().parents[1]


def run_python(arguments, environment):
    process_environment = os.environ.copy()
    process_environment.update(environment)
    return subprocess.run(
        [sys.executable, "-B", "-c", arguments],
        cwd=repository_root,
        env=process_environment,
        capture_output=True,
        text=True,
        check=False,
    )


class DatabaseStartupStageATests(unittest.TestCase):
    def test_staging_requires_jwt_secret(self):
        process = run_python(
            "from app.core.security import SECRET_KEY; print(len(SECRET_KEY))",
            {
                "APP_ENV": "staging",
                "JWT_SECRET_KEY": "",
            },
        )
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("JWT_SECRET_KEY must be set in staging and production", process.stderr)

    def test_staging_rejects_short_jwt_secret(self):
        process = run_python(
            "from app.core.security import SECRET_KEY",
            {
                "APP_ENV": "staging",
                "JWT_SECRET_KEY": "too-short",
            },
        )
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("JWT_SECRET_KEY must contain at least 32 characters", process.stderr)

    def test_development_can_generate_ephemeral_jwt_secret(self):
        process = run_python(
            "from app.core.security import SECRET_KEY; print(len(SECRET_KEY))",
            {
                "APP_ENV": "development",
                "JWT_SECRET_KEY": "",
            },
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertGreaterEqual(int(process.stdout.strip()), 32)

    def test_development_database_default_uses_demo_data_path(self):
        process = run_python(
            "from app.core.config import get_database_url; print(get_database_url())",
            {
                "APP_ENV": "development",
                "DATABASE_URL": "",
            },
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stdout.strip(), "sqlite:///./data/gfi_dental_demo.db")

    def test_staging_rejects_sqlite_database_url(self):
        process = run_python(
            "from app.core.config import get_database_url; get_database_url()",
            {
                "APP_ENV": "staging",
                "DATABASE_URL": "sqlite:///./staging.db",
            },
        )
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("DATABASE_URL must use PostgreSQL", process.stderr)

    def test_production_postgresql_url_selects_psycopg_driver(self):
        process = run_python(
            "from app.core.config import get_database_url; print(get_database_url())",
            {
                "APP_ENV": "production",
                "DATABASE_URL": "postgresql://localhost/gfi_test",
            },
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(
            process.stdout.strip(),
            "postgresql+psycopg://localhost/gfi_test",
        )

    def test_development_init_is_explicit_and_does_not_seed_records(self):
        with tempfile.TemporaryDirectory(prefix="gfi-stage-a-") as directory:
            database_path = Path(directory) / "development.db"
            database_url = f"sqlite:///{database_path}"
            process = run_python(
                (
                    "from app.main import app;"
                    "from app.core.database import SessionLocal;"
                    "from sqlalchemy import text;"
                    "db=SessionLocal();"
                    "print(app.title);"
                    "print(db.execute(text('select count(*) from sqlite_master where type=\\\"table\\\"')).scalar());"
                    "print(db.execute(text('select count(*) from patients')).scalar());"
                    "db.close()"
                ),
                {
                    "APP_ENV": "development",
                    "DATABASE_URL": database_url,
                    "GFI_INIT_DATABASE": "true",
                    "GFI_SEED_DEMO_DATA": "true",
                    "JWT_SECRET_KEY": "stage-a-development-test-secret-at-least-32",
                },
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            lines = process.stdout.strip().splitlines()
            self.assertEqual(lines[0], "GFI Dental OS API")
            self.assertGreater(int(lines[1]), 0)
            self.assertEqual(int(lines[2]), 0)

    def test_development_import_without_init_does_not_create_tables(self):
        with tempfile.TemporaryDirectory(prefix="gfi-stage-a-") as directory:
            database_path = Path(directory) / "import-only.db"
            process = run_python(
                "from app.main import app; print(app.title)",
                {
                    "APP_ENV": "development",
                    "DATABASE_URL": f"sqlite:///{database_path}",
                    "GFI_INIT_DATABASE": "false",
                    "GFI_SEED_DEMO_DATA": "true",
                    "JWT_SECRET_KEY": "stage-a-development-test-secret-at-least-32",
                },
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertFalse(database_path.exists())

    def test_production_requires_database_url(self):
        process_environment = os.environ.copy()
        process_environment.update({
            "APP_ENV": "production",
            "GFI_INIT_DATABASE": "false",
            "JWT_SECRET_KEY": "stage-a-production-test-secret-at-least-32",
        })
        process_environment.pop("DATABASE_URL", None)
        process = subprocess.run(
            [sys.executable, "-B", "-c", "from app.main import app"],
            cwd=repository_root,
            env=process_environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("DATABASE_URL", process.stderr)

    def test_production_rejects_startup_initialization(self):
        with tempfile.TemporaryDirectory(prefix="gfi-stage-a-") as directory:
            database_path = Path(directory) / "production.db"
            process = run_python(
                "from app.main import app",
                {
                    "APP_ENV": "production",
                    "DATABASE_URL": "postgresql://localhost/dental_test",
                    "GFI_WORKFORCE_DATABASE_URL": "postgresql://localhost/workforce_test",
                    "GFI_INIT_DATABASE": "true",
                    "JWT_SECRET_KEY": "stage-a-production-test-secret-at-least-32",
                },
            )
            self.assertNotEqual(process.returncode, 0)
            self.assertIn("GFI_INIT_DATABASE", process.stderr)
            self.assertFalse(database_path.exists())

    def test_invalid_app_environment_fails_clearly(self):
        process = run_python(
            "from app.core.config import get_app_environment; get_app_environment()",
            {
                "APP_ENV": "qa",
                "DATABASE_URL": "sqlite:///./unused.db",
            },
        )
        self.assertNotEqual(process.returncode, 0)
        self.assertIn("APP_ENV", process.stderr)


if __name__ == "__main__":
    unittest.main()
