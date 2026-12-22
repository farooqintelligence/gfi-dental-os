import os
from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import get_app_environment, require_postgresql_database_url


WorkforceBase = declarative_base()


def get_workforce_database_url() -> str:
    environment = get_app_environment()
    configured_url = os.environ.get("GFI_WORKFORCE_DATABASE_URL", "").strip()
    if environment in {"staging", "production"}:
        if not configured_url:
            raise RuntimeError(
                "GFI_WORKFORCE_DATABASE_URL is required in staging and production"
            )
        workforce_url = require_postgresql_database_url(
            configured_url,
            "GFI_WORKFORCE_DATABASE_URL",
        )
    else:
        workforce_url = configured_url or "sqlite:///./gfi_workforce.db"

    database_url = workforce_url
    if not database_url:
        raise RuntimeError("GFI_WORKFORCE_DATABASE_URL must not be empty")

    workforce_url = make_url(database_url)
    if environment not in {"staging", "production"} and workforce_url.get_backend_name() != "sqlite":
        raise RuntimeError("GFI_WORKFORCE_DATABASE_URL must use SQLite")

    _ensure_separate_from_dental_database(workforce_url)
    return database_url


def _ensure_separate_from_dental_database(workforce_url) -> None:
    dental_database_url = os.environ.get("DATABASE_URL", "").strip()
    if dental_database_url:
        dental_url = make_url(dental_database_url)
        same_sqlite = (
            workforce_url.get_backend_name() == "sqlite"
            and dental_url.get_backend_name() == "sqlite"
            and _same_sqlite_database(workforce_url, dental_url)
        )
        same_postgresql = (
            workforce_url.get_backend_name() == "postgresql"
            and dental_url.get_backend_name() == "postgresql"
            and workforce_url.host == dental_url.host
            and workforce_url.port == dental_url.port
            and workforce_url.database == dental_url.database
        )
        if same_sqlite or same_postgresql:
            raise RuntimeError(
                "The Workforce database must be separate from DATABASE_URL"
            )


def _same_sqlite_database(workforce_url, dental_url) -> bool:
    workforce_path = workforce_url.database
    dental_path = dental_url.database
    if not workforce_path or not dental_path:
        return workforce_url == dental_url
    if workforce_path == ":memory:" or dental_path == ":memory:":
        return workforce_path == dental_path
    return Path(workforce_path).resolve() == Path(dental_path).resolve()


def create_workforce_engine(database_url: Optional[str] = None):
    selected_url = database_url or get_workforce_database_url()
    parsed_url = make_url(selected_url)
    if parsed_url.get_backend_name() == "postgresql":
        parsed_url = parsed_url.set(drivername="postgresql+psycopg")
        selected_url = parsed_url.render_as_string(hide_password=False)
    elif parsed_url.get_backend_name() != "sqlite":
        raise RuntimeError("The Workforce database must use SQLite")
    _ensure_separate_from_dental_database(parsed_url)

    engine_options = {}
    if parsed_url.get_backend_name() == "sqlite":
        engine_options["connect_args"] = {"check_same_thread": False}
    else:
        engine_options["pool_pre_ping"] = True
    return create_engine(selected_url, **engine_options)


DATABASE_URL = get_workforce_database_url()
engine = create_workforce_engine(DATABASE_URL)
WorkforceSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def get_workforce_db():
    database = WorkforceSessionLocal()
    try:
        yield database
    finally:
        database.close()


def initialize_workforce_schema() -> None:
    from app.core.config import get_app_environment

    environment = get_app_environment()
    raw_requested = os.environ.get("GFI_INIT_WORKFORCE_DATABASE", "").strip().lower()
    if raw_requested not in {"", "0", "1", "false", "true", "no", "yes"}:
        raise RuntimeError("GFI_INIT_WORKFORCE_DATABASE must be a boolean value")
    requested = raw_requested in {"1", "true", "yes"}
    if environment in {"staging", "production"}:
        if requested:
            raise RuntimeError(
                "GFI_INIT_WORKFORCE_DATABASE is not allowed in staging or production"
            )
        if not os.environ.get("GFI_WORKFORCE_DATABASE_URL", "").strip():
            raise RuntimeError(
                "GFI_WORKFORCE_DATABASE_URL is required in staging and production"
            )
        return
    if not requested:
        return

    WorkforceBase.metadata.create_all(bind=engine)
