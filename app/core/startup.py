import logging

from sqlalchemy import text

from app.core.config import (
    development_database_initialization_requested,
    get_app_environment,
)
from app.core.database import Base, engine


logger = logging.getLogger(__name__)


def initialize_database_for_startup() -> None:
    environment = get_app_environment()
    requested = development_database_initialization_requested()

    if environment in {"staging", "production"}:
        if requested:
            raise RuntimeError(
                "GFI_INIT_DATABASE is not allowed in staging or production"
            )
        return

    if requested:
        Base.metadata.create_all(bind=engine)
        logger.info(
            "Development/test database schema created from SQLAlchemy metadata",
        )


def verify_postgres_runtime_role(target_engine=None) -> dict[str, object] | None:
    """Verify PostgreSQL runtime connections cannot bypass Row-Level Security."""
    active_engine = target_engine or engine
    if active_engine.dialect.name != "postgresql":
        return None

    with active_engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT current_user AS role_name, "
                "       r.rolsuper AS is_superuser, "
                "       r.rolbypassrls AS bypass_rls "
                "FROM pg_roles r "
                "WHERE r.rolname = current_user"
            )
        ).mappings().one()

    role_info: dict[str, object] = {
        "role_name": str(row["role_name"]),
        "is_superuser": bool(row["is_superuser"]),
        "bypass_rls": bool(row["bypass_rls"]),
    }
    if role_info["is_superuser"] or role_info["bypass_rls"]:
        message = (
            f"PostgreSQL runtime role '{role_info['role_name']}' bypasses RLS "
            f"(rolsuper={role_info['is_superuser']}, rolbypassrls={role_info['bypass_rls']}). "
            "Configure DATABASE_URL with least-privilege NOBYPASSRLS role 'gfi_app_runtime' "
            "and reserve owner credentials for MIGRATION_DATABASE_URL."
        )
        if get_app_environment() in {"staging", "production"}:
            raise RuntimeError(message)
        logger.warning(message)
    else:
        logger.info(
            "Verified least-privilege PostgreSQL runtime role '%s' (NOBYPASSRLS)",
            role_info["role_name"],
        )
    return role_info
