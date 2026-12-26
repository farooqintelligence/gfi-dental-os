import os

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from dotenv import load_dotenv

load_dotenv(override=False)


SUPPORTED_APP_ENVIRONMENTS = {"development", "test", "staging", "production"}
TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}


def get_app_environment() -> str:
    environment = os.environ.get("APP_ENV", "development").strip().lower()
    if environment not in SUPPORTED_APP_ENVIRONMENTS:
        raise RuntimeError(
            "APP_ENV must be one of: development, test, staging, production"
        )
    return environment


def normalize_database_url(database_url: str) -> str:
    """Normalize bare postgres:// / postgresql:// URLs to psycopg v3 driver."""
    try:
        parsed_url = make_url(database_url)
    except ArgumentError:
        return database_url
    if parsed_url.drivername in {"postgres", "postgresql"}:
        return parsed_url.set(drivername="postgresql+psycopg").render_as_string(
            hide_password=False,
        )
    return database_url


def get_database_url() -> str:
    environment = get_app_environment()
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if database_url:
        if environment in {"staging", "production"}:
            return require_postgresql_database_url(database_url, "DATABASE_URL")
        return normalize_database_url(database_url)
    if environment in {"staging", "production"}:
        raise RuntimeError("DATABASE_URL is required for staging and production")
    return "sqlite:///./data/gfi_dental_demo.db"


def get_migration_database_url() -> str:
    """Return the database URL used by Alembic migrations.

    Prefers ``MIGRATION_DATABASE_URL`` (owner/migrator credentials) so FastAPI
    can bind ``DATABASE_URL`` to the least-privilege ``gfi_app_runtime`` role.
    Falls back to ``DATABASE_URL`` for local SQLite and single-DSN setups.
    """
    raw_migration_url = os.environ.get("MIGRATION_DATABASE_URL", "").strip()
    if raw_migration_url:
        if raw_migration_url.startswith(("postgres://", "postgresql://", "postgresql+")):
            return require_postgresql_database_url(
                raw_migration_url, "MIGRATION_DATABASE_URL"
            )
        return normalize_database_url(raw_migration_url)

    raw_database_url = os.environ.get("DATABASE_URL", "").strip()
    if raw_database_url:
        if raw_database_url.startswith(("postgres://", "postgresql://", "postgresql+")):
            return require_postgresql_database_url(raw_database_url, "DATABASE_URL")
        return normalize_database_url(raw_database_url)

    return get_database_url()


def require_postgresql_database_url(database_url: str, setting_name: str) -> str:
    try:
        parsed_url = make_url(database_url)
    except ArgumentError as exc:
        raise RuntimeError(f"{setting_name} must be a valid PostgreSQL URL") from exc

    if parsed_url.get_backend_name() not in {"postgresql", "postgres"}:
        raise RuntimeError(
            f"{setting_name} must use PostgreSQL in staging and production"
        )

    if parsed_url.drivername in {"postgres", "postgresql"}:
        parsed_url = parsed_url.set(drivername="postgresql+psycopg")
    return parsed_url.render_as_string(hide_password=False)


def demo_mode_enabled() -> bool:
    raw_value = os.environ.get("DEMO_MODE", "false").strip().lower()
    if raw_value not in TRUE_VALUES | FALSE_VALUES:
        raise RuntimeError("DEMO_MODE must be a boolean value")
    enabled = raw_value in TRUE_VALUES
    if enabled and get_app_environment() in {"staging", "production"}:
        raise RuntimeError("DEMO_MODE is not allowed in staging or production")
    return enabled


def external_ai_egress_enabled() -> bool:
    raw_value = os.environ.get("ALLOW_EXTERNAL_AI_DATA_EGRESS", "false").strip().lower()
    if raw_value not in TRUE_VALUES | FALSE_VALUES:
        raise RuntimeError("ALLOW_EXTERNAL_AI_DATA_EGRESS must be a boolean value")
    return raw_value in TRUE_VALUES


def development_database_initialization_requested() -> bool:
    raw_value = os.environ.get("GFI_INIT_DATABASE", "").strip().lower()
    if raw_value not in {"", *TRUE_VALUES, *FALSE_VALUES}:
        raise RuntimeError("GFI_INIT_DATABASE must be a boolean value")
    return raw_value in TRUE_VALUES


def get_embedding_model() -> str:
    """Return the configured Gemini embedding model name."""
    model = os.environ.get("EMBEDDING_MODEL", "gemini-embedding-001").strip()
    if not model:
        raise RuntimeError("EMBEDDING_MODEL must not be empty")
    return model


def get_embedding_dim() -> int:
    """Return the configured vector embedding dimension (default 768 for Gemini)."""
    raw_dim = os.environ.get("EMBEDDING_DIM", "768").strip()
    try:
        dim = int(raw_dim)
    except ValueError as exc:
        raise RuntimeError("EMBEDDING_DIM must be a positive integer") from exc
    if dim <= 0 or dim > 4096:
        raise RuntimeError("EMBEDDING_DIM must be between 1 and 4096")
    return dim
