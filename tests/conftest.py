"""Pytest configuration and fixtures."""

from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.deps import get_celery_app
from app.main import app

# Import models to register them with SQLModel
from core import models  # noqa: F401  # pyright: ignore[reportUnusedImport]
from core.db import get_session


@pytest.fixture(name="engine")
def engine_fixture() -> Engine:
    """Create test database engine."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    return engine


@pytest.fixture(name="session")
def session_fixture(engine: Engine) -> Generator[Session, None, None]:
    """Create test database session."""
    with Session(engine) as session:
        yield session


@pytest.fixture(name="mock_celery")
def mock_celery_fixture() -> MagicMock:
    """Create mock Celery app that doesn't require Redis.

    For template tasks, this mock calls the actual simulator functions
    to return real data, simulating what the worker would do.
    """
    from simulator.templating import (
        get_default_space_type_params,
        get_space_types,
        list_available_templates,
        load_template_metadata,
    )

    mock_celery = MagicMock()

    def mock_send_task(task_name: str, args: list[Any] | None = None, **kwargs: Any) -> MagicMock:
        """Mock send_task that returns results for template tasks."""
        mock_result = MagicMock()
        mock_result.id = "mock-task-id"
        args = args or []

        # Handle template tasks by calling actual simulator functions
        if task_name == "worker.tasks.list_templates":
            mock_result.get.return_value = list_available_templates()
        elif task_name == "worker.tasks.get_template_metadata":
            template_name = args[0] if args else "AMZL_v0"
            metadata = load_template_metadata(template_name)
            default_params = get_default_space_type_params(template_name)
            mock_result.get.return_value = {
                "template_name": template_name,
                "space_types": metadata.get("space_types", []),
                "default_params": {k: v.model_dump() for k, v in default_params.items()},
            }
        elif task_name == "worker.tasks.get_template_space_types":
            template_name = args[0] if args else "AMZL_v0"
            mock_result.get.return_value = get_space_types(template_name)
        elif task_name == "worker.tasks.get_space_type_defaults":
            template_name = args[0] if len(args) > 0 else "AMZL_v0"
            space_type = args[1] if len(args) > 1 else "Office"
            default_params = get_default_space_type_params(template_name)
            if space_type in default_params:
                mock_result.get.return_value = default_params[space_type].model_dump()
            else:
                mock_result.get.return_value = None
        elif task_name == "worker.tasks.check_energyplus_version":
            # Default: EnergyPlus not available (can be overridden in individual tests)
            mock_result.get.return_value = {
                "available": False,
                "version_output": None,
                "exit_code": None,
                "error": "EnergyPlus executable not found",
                "executable": None,
            }
        else:
            # Default mock behavior for other tasks
            mock_result.get.return_value = None

        return mock_result

    mock_celery.send_task.side_effect = mock_send_task
    # Store the mock_send_task function so tests can wrap/modify it
    mock_celery._default_send_task = mock_send_task
    return mock_celery


@pytest.fixture(name="mock_redis")
def mock_redis_fixture() -> MagicMock:
    """Create mock Redis client."""
    mock_redis = MagicMock()
    # Mock ping to return True for health checks
    mock_redis.ping.return_value = True
    # Mock get to return None by default (cache miss)
    mock_redis.get.return_value = None
    # Mock setex to do nothing (cache write)
    mock_redis.setex.return_value = True
    return mock_redis


@pytest.fixture(name="client")
def client_fixture(
    session: Session, mock_celery: MagicMock, mock_redis: MagicMock
) -> Generator[TestClient, Any, None]:
    """Create test client with overridden database, Celery, and Redis dependencies."""
    from app.deps import get_redis

    # Worker health cache is now managed by Redis (mocked), so no need to clear it manually

    def get_session_override() -> Generator[Session, None, None]:
        yield session

    def get_celery_override() -> MagicMock:
        return mock_celery

    def get_redis_override() -> Generator[MagicMock, None, None]:
        yield mock_redis

    app.dependency_overrides[get_session] = get_session_override
    app.dependency_overrides[get_celery_app] = get_celery_override
    app.dependency_overrides[get_redis] = get_redis_override
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()
