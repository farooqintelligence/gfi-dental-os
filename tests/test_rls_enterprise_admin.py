"""Unit tests for transaction-local enterprise admin PostgreSQL RLS bindings."""

from types import SimpleNamespace

from app.core.database import (
    ENTERPRISE_ADMIN_KEY,
    TENANT_CLINIC_ID_KEY,
    _bind_tenant_on_begin,
    bind_enterprise_admin,
    clear_enterprise_admin,
    get_db,
)


class _FakeConnection:
    def __init__(self, dialect_name: str = "postgresql"):
        self.dialect = SimpleNamespace(name=dialect_name)
        self.calls: list[tuple[str, dict | None]] = []

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params))


class _FakeSession:
    def __init__(self, dialect_name: str = "postgresql", in_tx: bool = True):
        self.info: dict = {}
        self._in_tx = in_tx
        self._bind = SimpleNamespace(dialect=SimpleNamespace(name=dialect_name))
        self.calls: list[tuple[str, dict | None]] = []

    def in_transaction(self) -> bool:
        return self._in_tx

    def get_bind(self):
        return self._bind

    def execute(self, statement, params=None):
        self.calls.append((str(statement), params))


def test_bind_and_clear_enterprise_admin_postgres():
    db = _FakeSession(dialect_name="postgresql", in_tx=True)
    bind_enterprise_admin(db)
    assert db.info[ENTERPRISE_ADMIN_KEY] is True
    assert len(db.calls) == 1
    assert "set_config('app.enterprise_admin', 'true', true)" in db.calls[0][0]

    clear_enterprise_admin(db)
    assert ENTERPRISE_ADMIN_KEY not in db.info
    assert len(db.calls) == 2
    assert "set_config('app.enterprise_admin', 'false', true)" in db.calls[1][0]


def test_bind_enterprise_admin_noop_sql_on_sqlite():
    db = _FakeSession(dialect_name="sqlite", in_tx=True)
    bind_enterprise_admin(db)
    assert db.info[ENTERPRISE_ADMIN_KEY] is True
    assert db.calls == []

    clear_enterprise_admin(db)
    assert ENTERPRISE_ADMIN_KEY not in db.info
    assert db.calls == []


def test_after_begin_rebinds_tenant_and_enterprise_admin_after_commit():
    session = _FakeSession(dialect_name="postgresql", in_tx=False)
    session.info[TENANT_CLINIC_ID_KEY] = 42
    session.info[ENTERPRISE_ADMIN_KEY] = True

    conn = _FakeConnection(dialect_name="postgresql")
    _bind_tenant_on_begin(session, None, conn)

    assert len(conn.calls) == 2
    assert "app.current_clinic_id" in conn.calls[0][0]
    assert conn.calls[0][1] == {"clinic_id": "42"}
    assert "set_config('app.enterprise_admin', 'true', true)" in conn.calls[1][0]


def test_get_db_clears_rls_session_info_on_close():
    gen = get_db()
    db = next(gen)
    db.info[TENANT_CLINIC_ID_KEY] = 7
    db.info[ENTERPRISE_ADMIN_KEY] = True
    try:
        next(gen)
    except StopIteration:
        pass
    assert TENANT_CLINIC_ID_KEY not in db.info
    assert ENTERPRISE_ADMIN_KEY not in db.info
