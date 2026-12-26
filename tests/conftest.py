"""Pytest session isolation bootstrap.

Forces deterministic offline test configuration *before* any ``app.*`` module is
imported and neutralizes ``dotenv.load_dotenv`` so local ``.env`` files are never
read during automated test runs.
"""
from __future__ import annotations

import atexit
import os
from pathlib import Path
import socket
import tempfile

import pytest

# Neutralize dotenv.load_dotenv BEFORE any app module imports it.
try:
    import dotenv

    dotenv.load_dotenv = lambda *args, **kwargs: False  # type: ignore[assignment]
except ImportError:
    pass

# Guard against double execution if a test imports `tests.conftest` directly.
_ALREADY_BOOTSTRAPPED = os.environ.get("_GFI_PYTEST_BOOTSTRAPPED") == "1"
if not _ALREADY_BOOTSTRAPPED:
    os.environ["_GFI_PYTEST_BOOTSTRAPPED"] = "1"
    _PYTEST_TEMP_DIR = tempfile.TemporaryDirectory(prefix="gfi-pytest-isolated-")
    atexit.register(_PYTEST_TEMP_DIR.cleanup)

    _ISOLATED_CLINIC_DB = Path(_PYTEST_TEMP_DIR.name) / "pytest_clinic.db"
    _ISOLATED_WORKFORCE_DB = Path(_PYTEST_TEMP_DIR.name) / "pytest_workforce.db"

    # Force safe, deterministic environment values (never read from .env).
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = f"sqlite:///{_ISOLATED_CLINIC_DB}"
    os.environ["MIGRATION_DATABASE_URL"] = ""
    os.environ["GFI_WORKFORCE_DATABASE_URL"] = f"sqlite:///{_ISOLATED_WORKFORCE_DB}"
    os.environ["JWT_SECRET_KEY"] = "pytest-synthetic-jwt-secret-key-at-least-32-chars"
    os.environ["DEMO_MODE"] = "false"
    os.environ["ALLOW_EXTERNAL_AI_DATA_EGRESS"] = "false"
    os.environ["GFI_INIT_DATABASE"] = "false"
    os.environ["GFI_INIT_WORKFORCE_DATABASE"] = "false"
    os.environ["GFI_WORKFORCE_WORKER_ENABLED"] = "false"
    os.environ["CORS_ALLOWED_ORIGINS"] = "https://app.example.test"

    for _secret_var in (
        "GEMINI_API_KEY",
        "REDIS_URL",
        "OPENAI_API_KEY",
        "OPENAI_API_BASE",
        "TELEPHONY_WEBHOOK_SECRET",
        "AGENT_CONTEXT_ENCRYPTION_KEY",
        "GFI_DEMO_PASSWORD",
    ):
        os.environ[_secret_var] = ""

# Record any blocked Supabase connection attempts as hard failures.
_ORIGINAL_CREATE_CONNECTION = socket.create_connection
_ORIGINAL_GETADDRINFO = socket.getaddrinfo
SUPABASE_BLOCKED_ATTEMPTS: list[str] = []


def _is_supabase_host(host: object) -> bool:
    return isinstance(host, (str, bytes)) and "supabase" in str(host).lower()


def _guarded_create_connection(address, *args, **kwargs):
    host = address[0] if isinstance(address, tuple) and address else ""
    if _is_supabase_host(host):
        SUPABASE_BLOCKED_ATTEMPTS.append(str(host))
        raise RuntimeError(f"Blocked unexpected network attempt to Supabase host during pytest: {host}")
    return _ORIGINAL_CREATE_CONNECTION(address, *args, **kwargs)


def _guarded_getaddrinfo(host, *args, **kwargs):
    if _is_supabase_host(host):
        SUPABASE_BLOCKED_ATTEMPTS.append(str(host))
        raise RuntimeError(f"Blocked unexpected DNS lookup for Supabase host during pytest: {host}")
    return _ORIGINAL_GETADDRINFO(host, *args, **kwargs)


socket.create_connection = _guarded_create_connection  # type: ignore[assignment]
socket.getaddrinfo = _guarded_getaddrinfo  # type: ignore[assignment]


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    test_database_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    has_postgres_url = test_database_url.startswith(("postgres://", "postgresql://", "postgresql+"))
    if has_postgres_url:
        return
    skip_postgres = pytest.mark.skip(
        reason="PostgreSQL-only test skipped; set TEST_DATABASE_URL to a PostgreSQL URL to enable.",
    )
    for item in items:
        if "postgres" in item.keywords:
            item.add_marker(skip_postgres)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if SUPABASE_BLOCKED_ATTEMPTS:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
