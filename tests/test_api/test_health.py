"""Test health check endpoints."""

from unittest.mock import MagicMock

from celery.exceptions import TimeoutError as CeleryTimeoutError
from fastapi.testclient import TestClient


def test_health_check_all_services_healthy(client: TestClient, mock_celery: MagicMock):
    """Test health check when all services including worker are healthy."""
    # Mock the Celery task result for successful EnergyPlus check
    mock_result = MagicMock()
    mock_result.get.return_value = {
        "available": True,
        "version_output": "EnergyPlus, Version 25.1.0",
        "exit_code": 0,
        "error": None,
        "executable": "/opt/energyplus/energyplus",
    }
    mock_celery.send_task.return_value = mock_result

    response = client.get("/healthz")
    assert response.status_code == 200
    data = response.json()

    assert data["status"] == "healthy"
    assert data["db"] == "connected"
    assert data["redis"] == "connected"
    assert "EnergyPlus, Version 25.1.0" in data["worker"]
    assert "timestamp" in data

    # Verify the correct task was called
    mock_celery.send_task.assert_called_once_with("worker.tasks.check_energyplus_version")
    mock_result.get.assert_called_once_with(timeout=5)


def test_health_check_worker_energyplus_not_available(client: TestClient, mock_celery: MagicMock):
    """Test health check when EnergyPlus is not available but other services are healthy."""
    # Mock the Celery task result for EnergyPlus not found
    mock_result = MagicMock()
    mock_result.get.return_value = {
        "available": False,
        "version_output": None,
        "exit_code": None,
        "error": "EnergyPlus executable not found",
        "executable": None,
    }
    mock_celery.send_task.return_value = mock_result

    response = client.get("/healthz")
    assert response.status_code == 200
    data = response.json()

    # Overall status is still healthy if db and redis are connected
    assert data["status"] == "healthy"
    assert data["db"] == "connected"
    assert data["redis"] == "connected"
    # Worker field shows the error message
    assert "not found" in data["worker"]
    assert "timestamp" in data


def test_health_check_worker_timeout(client: TestClient, mock_celery: MagicMock):
    """Test health check when worker times out."""
    # Mock the Celery task to raise timeout
    mock_result = MagicMock()
    mock_result.get.side_effect = CeleryTimeoutError("Task timed out")
    mock_celery.send_task.return_value = mock_result

    response = client.get("/healthz")
    assert response.status_code == 200
    data = response.json()

    # Overall status is still healthy if db and redis are connected
    assert data["status"] == "healthy"
    assert data["db"] == "connected"
    assert data["redis"] == "connected"
    # Worker is marked as unavailable
    assert data["worker"] == "unavailable"
    assert "timestamp" in data


def test_health_check_worker_connection_error(client: TestClient, mock_celery: MagicMock):
    """Test health check when there's a worker connection error."""
    # Mock send_task to raise ConnectionError
    mock_celery.send_task.side_effect = ConnectionError("Failed to connect to Redis")

    response = client.get("/healthz")
    assert response.status_code == 200
    data = response.json()

    # Overall status is still healthy if db and redis are connected
    # (Redis health is checked separately via redis.ping())
    assert data["status"] == "healthy"
    assert data["db"] == "connected"
    assert data["redis"] == "connected"
    # Worker is marked as unavailable
    assert data["worker"] == "unavailable"


def test_health_check_worker_unexpected_error(client: TestClient, mock_celery: MagicMock):
    """Test health check with unexpected worker error."""
    # Mock get to raise unexpected exception
    mock_result = MagicMock()
    mock_result.get.side_effect = RuntimeError("Unexpected error")
    mock_celery.send_task.return_value = mock_result

    response = client.get("/healthz")
    assert response.status_code == 200
    data = response.json()

    # Health check doesn't fail, worker just marked as unavailable
    assert data["status"] == "healthy"
    assert data["db"] == "connected"
    assert data["redis"] == "connected"
    assert data["worker"] == "unavailable"


def test_health_check_worker_caching(
    client: TestClient, mock_celery: MagicMock, mock_redis: MagicMock
):
    """Test that worker health check results are cached to prevent queue pollution."""
    # Mock the Celery task result
    mock_result = MagicMock()
    mock_result.get.return_value = {
        "available": True,
        "version_output": "EnergyPlus, Version 25.1.0",
        "exit_code": 0,
        "error": None,
        "executable": "/opt/energyplus/energyplus",
    }
    mock_celery.send_task.return_value = mock_result

    # Configure Redis mock to simulate caching behavior:
    # First call: cache miss (returns None), then cache is written via setex
    # Second+ calls: cache hit (returns cached value)
    cache_value = "EnergyPlus, Version 25.1.0"
    mock_redis.get.side_effect = [None, cache_value, cache_value]

    # First request - should hit the worker (cache miss)
    response1 = client.get("/healthz")
    assert response1.status_code == 200
    assert "EnergyPlus, Version 25.1.0" in response1.json()["worker"]
    assert mock_celery.send_task.call_count == 1
    # Verify cache was written
    assert mock_redis.setex.call_count == 1

    # Second request immediately after - should use cache (no new task)
    response2 = client.get("/healthz")
    assert response2.status_code == 200
    assert "EnergyPlus, Version 25.1.0" in response2.json()["worker"]
    # Verify no additional task was sent (still only 1 call)
    assert mock_celery.send_task.call_count == 1

    # Third request - should also use cache
    response3 = client.get("/healthz")
    assert response3.status_code == 200
    assert "EnergyPlus, Version 25.1.0" in response3.json()["worker"]
    # Still only 1 call to Celery
    assert mock_celery.send_task.call_count == 1
