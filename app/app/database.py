"""Compatibility database bridge for existing enterprise imports."""

from app.core.database import Base, engine, SessionLocal, get_db, SQLALCHEMY_DATABASE_URL


DATABASE_URL = SQLALCHEMY_DATABASE_URL

__all__ = ["Base", "engine", "SessionLocal", "get_db", "DATABASE_URL"]