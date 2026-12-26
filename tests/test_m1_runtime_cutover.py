"""Offline unit tests for M1 DSN split, BYPASSRLS startup guard, and voice egress gate."""

import asyncio
import logging
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.core.config import get_migration_database_url
from app.core.startup import verify_postgres_runtime_role
from app.services.gemini_voice import create_gemini_live_session


class _FakeResult:
    def __init__(self, row: dict[str, object]):
        self._row = row

    def mappings(self):
        return self

    def one(self):
        return self._row


class _FakeConn:
    def __init__(self, row: dict[str, object]):
        self._row = row

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, _stmt):
        return _FakeResult(self._row)


class _FakeEngine:
    def __init__(self, dialect_name: str, row: dict[str, object] | None = None):
        self.dialect = SimpleNamespace(name=dialect_name)
        self._row = row or {}

    def connect(self):
        return _FakeConn(self._row)


def test_get_migration_database_url_prefers_migration_dsn_and_normalizes():
    with patch.dict(
        os.environ,
        {
            "DATABASE_URL": "postgresql+psycopg://gfi_app_runtime:pw@db.internal:5432/gfi",
            "MIGRATION_DATABASE_URL": "postgres://postgres:ownerpw@db.internal:5432/gfi",
        },
        clear=False,
    ):
        url = get_migration_database_url()
    assert url == "postgresql+psycopg://postgres:ownerpw@db.internal:5432/gfi"


def test_get_migration_database_url_falls_back_to_database_url():
    with patch.dict(
        os.environ,
        {
            "DATABASE_URL": "sqlite:///./data/local_fallback.db",
            "MIGRATION_DATABASE_URL": "",
        },
        clear=False,
    ):
        assert get_migration_database_url() == "sqlite:///./data/local_fallback.db"


def test_verify_postgres_runtime_role_noop_on_sqlite():
    assert verify_postgres_runtime_role(_FakeEngine("sqlite")) is None


@pytest.mark.parametrize("env_name", ["staging", "production"])
def test_verify_postgres_runtime_role_blocks_bypassrls_in_prod_like_envs(env_name: str):
    elevated = _FakeEngine(
        "postgresql",
        {"role_name": "postgres", "is_superuser": False, "bypass_rls": True},
    )
    with patch.dict(os.environ, {"APP_ENV": env_name}, clear=False):
        with pytest.raises(RuntimeError, match="bypasses RLS"):
            verify_postgres_runtime_role(elevated)


def test_verify_postgres_runtime_role_warns_in_development(caplog):
    elevated = _FakeEngine(
        "postgresql",
        {"role_name": "postgres", "is_superuser": True, "bypass_rls": True},
    )
    with patch.dict(os.environ, {"APP_ENV": "development"}, clear=False):
        with caplog.at_level(logging.WARNING):
            info = verify_postgres_runtime_role(elevated)
    assert info == {"role_name": "postgres", "is_superuser": True, "bypass_rls": True}
    assert any("bypasses RLS" in rec.message for rec in caplog.records)


def test_verify_postgres_runtime_role_allows_nobypassrls_in_production():
    least_priv = _FakeEngine(
        "postgresql",
        {"role_name": "gfi_app_runtime", "is_superuser": False, "bypass_rls": False},
    )
    with patch.dict(os.environ, {"APP_ENV": "production"}, clear=False):
        info = verify_postgres_runtime_role(least_priv)
    assert info == {
        "role_name": "gfi_app_runtime",
        "is_superuser": False,
        "bypass_rls": False,
    }


def test_gemini_voice_fails_closed_when_global_or_tenant_egress_disabled():
    with patch.dict(os.environ, {"ALLOW_EXTERNAL_AI_DATA_EGRESS": "false"}, clear=False):
        with pytest.raises(PermissionError, match="deployment policy"):
            asyncio.run(create_gemini_live_session(tenant_egress_allowed=True))

    with patch.dict(os.environ, {"ALLOW_EXTERNAL_AI_DATA_EGRESS": "true"}, clear=False):
        with pytest.raises(PermissionError, match="Tenant AI policy"):
            asyncio.run(create_gemini_live_session(tenant_egress_allowed=False))


def test_gemini_voice_connects_only_when_both_egress_gates_enabled():
    fake_client = MagicMock()
    fake_client.aio.live.connect.return_value = "live-session-handle"
    with patch.dict(os.environ, {"ALLOW_EXTERNAL_AI_DATA_EGRESS": "true"}, clear=False):
        with patch("app.services.gemini_voice.create_gemini_client", return_value=fake_client):
            handle = asyncio.run(create_gemini_live_session(tenant_egress_allowed=True))
    assert handle == "live-session-handle"
    fake_client.aio.live.connect.assert_called_once()
