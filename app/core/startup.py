import logging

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
