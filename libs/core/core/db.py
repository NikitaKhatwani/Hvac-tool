"""Database session management and engine factory."""

from collections.abc import Generator
from typing import TypeAlias

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import Session, SQLModel

from core.config import get_settings


def get_engine() -> Engine:
    """Create SQLAlchemy engine from settings."""
    settings = get_settings()
    return create_engine(
        str(settings.database_url),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        echo=False,
    )


SessionFactory: TypeAlias = sessionmaker[Session]


def create_session_factory() -> SessionFactory:
    """Create session factory for dependency injection."""
    engine = get_engine()
    return sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


SessionLocal: SessionFactory = create_session_factory()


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
