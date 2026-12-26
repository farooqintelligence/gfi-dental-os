from logging.config import fileConfig
import os

from sqlalchemy import create_engine, pool
from dotenv import load_dotenv

from alembic import context
from app.core.config import (
    get_database_url,
    normalize_database_url,
    require_postgresql_database_url,
)

config = context.config
load_dotenv(override=False)

raw_database_url = os.environ.get("DATABASE_URL", "").strip()
if raw_database_url:
    database_url = (
        require_postgresql_database_url(raw_database_url, "DATABASE_URL")
        if raw_database_url.startswith(("postgres://", "postgresql://", "postgresql+"))
        else normalize_database_url(raw_database_url)
    )
else:
    database_url = get_database_url()
# Escape '%' for ConfigParser interpolation; never log credentials.
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

from app.core.database import Base
from app.models import models as _models  # noqa: F401
from app.models import enterprise_saas as _enterprise_saas  # noqa: F401
from app.models import model_gateway as _model_gateway  # noqa: F401

target_metadata = Base.metadata


def _is_sqlite(url: str) -> bool:
    return url.lower().startswith("sqlite")


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=_is_sqlite(database_url),
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = create_engine(
        database_url,
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=connection.dialect.name == "sqlite",
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
