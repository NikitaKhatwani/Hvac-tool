"""Pytest configuration and fixtures."""

from collections.abc import Generator
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.deps import get_celery_app
from app.main import app

# Import models to register them with SQLModel
from core import models  # noqa: F401
from core.db import get_session


@pytest.fixture(name="engine")
def engine_fixture():
    """Create test database engine."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture(name="session")
def session_fixture(engine):
    """Create test database session."""
    with Session(engine) as session:
        yield session


@pytest.fixture(name="mock_celery")
def mock_celery_fixture():
    """Create mock Celery app that doesn't require Redis."""
    mock_celery = MagicMock()
    # Mock send_task to return a mock AsyncResult
    mock_result = MagicMock()
    mock_result.id = "mock-task-id"
    mock_celery.send_task.return_value = mock_result
    return mock_celery


@pytest.fixture(name="mock_redis")
def mock_redis_fixture():
    """Create mock Redis client."""
    mock_redis = MagicMock()
    # Mock ping to return True for health checks
    mock_redis.ping.return_value = True
    return mock_redis


@pytest.fixture(name="client")
def client_fixture(session: Session, mock_celery, mock_redis):
    """Create test client with overridden database, Celery, and Redis dependencies."""
    from app.deps import get_redis
    from app.routers import health

    # Clear worker health cache before each test to prevent test pollution
    health._worker_health_cache["result"] = None
    health._worker_health_cache["timestamp"] = None

    def get_session_override() -> Generator[Session, None, None]:
        yield session

    def get_celery_override():
        return mock_celery

    def get_redis_override() -> Generator[MagicMock, None, None]:
        yield mock_redis

    app.dependency_overrides[get_session] = get_session_override
    app.dependency_overrides[get_celery_app] = get_celery_override
    app.dependency_overrides[get_redis] = get_redis_override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()
    # Clear cache after test as well
    health._worker_health_cache["result"] = None
    health._worker_health_cache["timestamp"] = None
