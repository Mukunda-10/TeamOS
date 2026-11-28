"""SQLAlchemy engine, session factory, and request-scoped session dependency."""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    """Base class for SQLAlchemy models registered with Alembic metadata."""


engine = create_engine(
    settings.database_url,
    connect_args={"init_command": "SET time_zone = '+00:00'"},
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield one session per request and always close it after use."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
