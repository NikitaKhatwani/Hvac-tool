"""Test API run endpoints."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_list_runs_empty():
    """Test listing runs when database is empty."""
    response = client.get("/runs")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_create_run():
    """Test creating a new simulation run."""
    params = {
        "params": {
            "floor_area": 1000.0,
            "window_to_wall_ratio": 0.3,
            "aspect_ratio": 1.5,
            "orientation": 0.0,
            "wall_u_value": 0.5,
            "roof_u_value": 0.3,
            "window_u_value": 2.0,
            "window_shgc": 0.4,
            "hvac_cop": 3.0,
            "ventilation_rate": 10.0,
            "weather_file_id": str(uuid4()),
        }
    }

    response = client.post("/runs", json=params)
    assert response.status_code == 201, response.json()
    data = response.json()
    assert "id" in data
    assert data["status"] == "pending"


def test_get_run_not_found():
    """Test getting a non-existent run."""
    fake_id = str(uuid4())
    response = client.get(f"/runs/{fake_id}")
    assert response.status_code == 404
