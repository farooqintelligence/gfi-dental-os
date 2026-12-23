import os

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.core.config import get_database_url


SQLALCHEMY_DATABASE_URL = get_database_url()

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


def set_postgres_tenant_context(db: Session, clinic_id: int) -> None:
    """Bind the transaction-local PostgreSQL RLS tenant setting (`app.current_clinic_id`).

    Uses parameterized ``set_config(..., is_local=true)`` (equivalent to ``SET LOCAL``,
    resetting automatically on commit/rollback) with zero string interpolation.
    Safely performs no action on non-PostgreSQL backends such as local SQLite.
    """
    if isinstance(clinic_id, bool) or not isinstance(clinic_id, int) or clinic_id <= 0:
        raise ValueError("clinic_id must be a positive integer")

    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return

    db.execute(
        text("SELECT set_config('app.current_clinic_id', :clinic_id, true)"),
        {"clinic_id": str(clinic_id)},
    )


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
