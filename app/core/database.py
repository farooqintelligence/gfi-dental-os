from contextlib import contextmanager
import os

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.core.config import get_database_url


SQLALCHEMY_DATABASE_URL = get_database_url()
TENANT_CLINIC_ID_KEY = "tenant_clinic_id"
ENTERPRISE_ADMIN_KEY = "enterprise_admin"

engine_options: dict = {}
if SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}
else:
    engine_options.update(
        {
            "pool_pre_ping": True,
            "pool_size": int(os.environ.get("DB_POOL_SIZE", "5")),
            "max_overflow": int(os.environ.get("DB_MAX_OVERFLOW", "10")),
            "pool_recycle": int(os.environ.get("DB_POOL_RECYCLE_SECONDS", "1800")),
        }
    )

engine = create_engine(SQLALCHEMY_DATABASE_URL, **engine_options)

if SQLALCHEMY_DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def _validate_clinic_id(clinic_id: int) -> None:
    if isinstance(clinic_id, bool) or not isinstance(clinic_id, int) or clinic_id <= 0:
        raise ValueError("clinic_id must be a positive integer")


@event.listens_for(Session, "after_begin")
def _bind_tenant_on_begin(session: Session, _transaction, connection) -> None:
    if connection.dialect.name != "postgresql":
        return
    tenant_clinic_id = session.info.get(TENANT_CLINIC_ID_KEY)
    if tenant_clinic_id is not None:
        connection.execute(
            text("SELECT set_config('app.current_clinic_id', :clinic_id, true)"),
            {"clinic_id": str(tenant_clinic_id)},
        )
    if session.info.get(ENTERPRISE_ADMIN_KEY) is True:
        connection.execute(
            text("SELECT set_config('app.enterprise_admin', 'true', true)")
        )


def set_postgres_tenant_context(db: Session, clinic_id: int) -> None:
    """Bind the transaction-local PostgreSQL RLS tenant setting (`app.current_clinic_id`).

    Uses parameterized ``set_config(..., is_local=true)`` (equivalent to ``SET LOCAL``,
    resetting automatically on commit/rollback) with zero string interpolation.
    Safely performs no action on non-PostgreSQL backends such as local SQLite.
    """
    _validate_clinic_id(clinic_id)

    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return

    db.execute(
        text("SELECT set_config('app.current_clinic_id', :clinic_id, true)"),
        {"clinic_id": str(clinic_id)},
    )


def bind_session_tenant(db: Session, clinic_id: int) -> None:
    """Persist ``clinic_id`` on ``db.info`` so every transaction re-binds RLS context."""
    _validate_clinic_id(clinic_id)
    db.info[TENANT_CLINIC_ID_KEY] = clinic_id
    if db.in_transaction():
        set_postgres_tenant_context(db, clinic_id)


def clear_session_tenant(db: Session) -> None:
    """Remove tenant binding from ``db.info`` and clear active PostgreSQL transaction GUC."""
    db.info.pop(TENANT_CLINIC_ID_KEY, None)
    if not db.in_transaction():
        return
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        db.execute(text("SELECT set_config('app.current_clinic_id', '', true)"))


def bind_enterprise_admin(db: Session) -> None:
    """Persist platform-admin flag on ``db.info`` for transaction-local enterprise RLS."""
    db.info[ENTERPRISE_ADMIN_KEY] = True
    if db.in_transaction():
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            db.execute(text("SELECT set_config('app.enterprise_admin', 'true', true)"))


def clear_enterprise_admin(db: Session) -> None:
    """Remove platform-admin flag from ``db.info`` and clear active PostgreSQL GUC."""
    db.info.pop(ENTERPRISE_ADMIN_KEY, None)
    if not db.in_transaction():
        return
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        db.execute(text("SELECT set_config('app.enterprise_admin', 'false', true)"))


@contextmanager
def scoped_tenant_context(db: Session, clinic_id: int):
    """Temporarily bind ``clinic_id`` for controlled cross-tenant or worker operations."""
    _validate_clinic_id(clinic_id)
    had_previous = TENANT_CLINIC_ID_KEY in db.info
    previous_clinic_id = db.info.get(TENANT_CLINIC_ID_KEY)
    bind_session_tenant(db, clinic_id)
    try:
        yield
    except BaseException:
        if db.in_transaction():
            db.rollback()
        raise
    finally:
        if had_previous and previous_clinic_id is not None:
            bind_session_tenant(db, previous_clinic_id)
        else:
            clear_session_tenant(db)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.info.pop(TENANT_CLINIC_ID_KEY, None)
        db.info.pop(ENTERPRISE_ADMIN_KEY, None)
        db.close()
