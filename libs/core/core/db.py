"""Database session management and engine factory."""

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import Session, SQLModel

from core.config import get_settings


def get_engine() -> Any:
    """Create SQLAlchemy engine from settings."""
    settings = get_settings()
    return create_engine(
        str(settings.database_url),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        echo=False,
    )


def create_session_factory() -> sessionmaker:
    """Create session factory for dependency injection."""
    engine = get_engine()
    return sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


SessionLocal = create_session_factory()


def get_session() -> Generator[Session, None, None]:
    """Dependency for FastAPI to provide database session."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def init_db() -> None:
    """Initialize database schema (create all tables)."""
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
