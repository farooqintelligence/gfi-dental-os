import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import inspect

from app.workforce.database import (
    WorkforceBase,
    create_workforce_engine,
    get_workforce_database_url,
)
from app.workforce.models import (
    WorkforceAgent,
    WorkforceAgentPermission,
    WorkforceApproval,
    WorkforceExecution,
    WorkforceTask,
)


class WorkforceDatabaseTests(unittest.TestCase):
    def test_schema_is_independent_and_contains_only_workforce_tables(self):
        with tempfile.TemporaryDirectory(prefix="gfi-workforce-stage-a-") as directory:
            database_path = Path(directory) / "workforce.db"
            engine = create_workforce_engine(f"sqlite:///{database_path}")
            try:
                WorkforceBase.metadata.create_all(bind=engine)
                tables = set(inspect(engine).get_table_names())
            finally:
                engine.dispose()

            self.assertEqual(
                tables,
                {
                    "workforce_agents",
                    "workforce_agent_permissions",
                    "workforce_approvals",
                    "workforce_executions",
                    "workforce_tasks",
                },
            )
            self.assertTrue(database_path.exists())
            self.assertEqual(WorkforceAgent.__tablename__, "workforce_agents")
            self.assertEqual(WorkforceTask.__tablename__, "workforce_tasks")
            self.assertEqual(
                WorkforceAgentPermission.__tablename__,
                "workforce_agent_permissions",
            )
            self.assertEqual(WorkforceApproval.__tablename__, "workforce_approvals")
            self.assertEqual(WorkforceExecution.__tablename__, "workforce_executions")

    def test_environment_database_url_cannot_match_dental_sqlite_database(self):
        with tempfile.TemporaryDirectory(prefix="gfi-workforce-isolation-") as directory:
            shared_path = Path(directory) / "shared.db"
            with patch.dict(
                os.environ,
                {
                    "GFI_WORKFORCE_DATABASE_URL": f"sqlite:///{shared_path}",
                    "DATABASE_URL": f"sqlite:///{shared_path}",
                },
                clear=False,
            ):
                with self.assertRaisesRegex(RuntimeError, "must be separate"):
                    get_workforce_database_url()

    def test_explicit_engine_cannot_target_dental_database(self):
        with tempfile.TemporaryDirectory(prefix="gfi-workforce-engine-") as directory:
            shared_path = Path(directory) / "shared.db"
            with patch.dict(
                os.environ,
                {"DATABASE_URL": f"sqlite:///{shared_path}"},
                clear=False,
            ):
                with self.assertRaisesRegex(RuntimeError, "must be separate"):
                    create_workforce_engine(f"sqlite:///{shared_path}")

    def test_environment_database_url_must_use_sqlite(self):
        with patch.dict(
            os.environ,
            {
                "GFI_WORKFORCE_DATABASE_URL": "postgresql://localhost/workforce",
                "DATABASE_URL": "sqlite:///./dental.db",
            },
            clear=False,
        ):
            with self.assertRaisesRegex(RuntimeError, "must use SQLite"):
                get_workforce_database_url()

    def test_production_workforce_requires_distinct_postgresql_database(self):
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "production",
                "GFI_WORKFORCE_DATABASE_URL": "postgresql://localhost/workforce",
                "DATABASE_URL": "postgresql://localhost/dental",
                "GFI_INIT_WORKFORCE_DATABASE": "false",
            },
            clear=False,
        ):
            workforce_url = get_workforce_database_url()
            self.assertEqual(
                workforce_url,
                "postgresql+psycopg://localhost/workforce",
            )
            engine = create_workforce_engine(workforce_url)
            try:
                self.assertEqual(engine.url.drivername, "postgresql+psycopg")
            finally:
                engine.dispose()

    def test_production_workforce_rejects_sqlite(self):
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "production",
                "GFI_WORKFORCE_DATABASE_URL": "sqlite:///./workforce.db",
                "DATABASE_URL": "postgresql://localhost/dental",
            },
            clear=False,
        ):
            with self.assertRaisesRegex(
                RuntimeError,
                "GFI_WORKFORCE_DATABASE_URL must use PostgreSQL",
            ):
                get_workforce_database_url()

    def test_schema_initialization_is_explicit(self):
        with tempfile.TemporaryDirectory(prefix="gfi-workforce-no-init-") as directory:
            database_path = Path(directory) / "not-created.db"
            with patch.dict(
                os.environ,
                {
                    "APP_ENV": "development",
                    "GFI_INIT_WORKFORCE_DATABASE": "false",
                    "GFI_WORKFORCE_DATABASE_URL": f"sqlite:///{database_path}",
                    "DATABASE_URL": f"sqlite:///{Path(directory) / 'dental.db'}",
                },
                clear=False,
            ):
                from app.workforce.database import initialize_workforce_schema

                initialize_workforce_schema()
            self.assertFalse(database_path.exists())

    def test_development_initialization_creates_only_workforce_schema(self):
        with tempfile.TemporaryDirectory(prefix="gfi-workforce-init-") as directory:
            database_path = Path(directory) / "workforce.db"
            dental_path = Path(directory) / "dental.db"
            workforce_engine = create_workforce_engine(f"sqlite:///{database_path}")
            try:
                with (
                    patch.dict(
                        os.environ,
                        {
                            "APP_ENV": "development",
                            "GFI_INIT_WORKFORCE_DATABASE": "true",
                            "DATABASE_URL": f"sqlite:///{dental_path}",
                        },
                        clear=False,
                    ),
                    patch("app.workforce.database.engine", workforce_engine),
                ):
                    from app.workforce.database import initialize_workforce_schema

                    initialize_workforce_schema()
                self.assertEqual(
                    set(inspect(workforce_engine).get_table_names()),
                    {
                        "workforce_agents",
                        "workforce_agent_permissions",
                        "workforce_approvals",
                        "workforce_executions",
                        "workforce_tasks",
                    },
                )
                self.assertFalse(dental_path.exists())
            finally:
                workforce_engine.dispose()

    def test_production_rejects_workforce_schema_initialization(self):
        with tempfile.TemporaryDirectory(prefix="gfi-workforce-production-") as directory:
            database_path = Path(directory) / "workforce.db"
            dental_path = Path(directory) / "dental.db"
            workforce_engine = create_workforce_engine(f"sqlite:///{database_path}")
            try:
                with (
                    patch.dict(
                        os.environ,
                        {
                            "APP_ENV": "production",
                            "GFI_INIT_WORKFORCE_DATABASE": "true",
                            "DATABASE_URL": f"sqlite:///{dental_path}",
                        },
                        clear=False,
                    ),
                    patch("app.workforce.database.engine", workforce_engine),
                ):
                    from app.workforce.database import initialize_workforce_schema

                    with self.assertRaisesRegex(RuntimeError, "not allowed"):
                        initialize_workforce_schema()
                self.assertFalse(database_path.exists())
                self.assertFalse(dental_path.exists())
            finally:
                workforce_engine.dispose()

    def test_production_requires_explicit_workforce_database_url(self):
        from app.workforce.database import initialize_workforce_schema

        with patch.dict(
            os.environ,
            {
                "APP_ENV": "production",
                "GFI_INIT_WORKFORCE_DATABASE": "false",
                "DATABASE_URL": "postgresql://localhost/dental",
            },
            clear=False,
        ):
            os.environ.pop("GFI_WORKFORCE_DATABASE_URL", None)
            with self.assertRaisesRegex(RuntimeError, "GFI_WORKFORCE_DATABASE_URL"):
                initialize_workforce_schema()

    def test_invalid_workforce_initialization_flag_fails_clearly(self):
        from app.workforce.database import initialize_workforce_schema

        with patch.dict(
            os.environ,
            {
                "APP_ENV": "development",
                "GFI_INIT_WORKFORCE_DATABASE": "sometimes",
            },
            clear=False,
        ):
            with self.assertRaisesRegex(RuntimeError, "must be a boolean"):
                initialize_workforce_schema()


if __name__ == "__main__":
    unittest.main()
