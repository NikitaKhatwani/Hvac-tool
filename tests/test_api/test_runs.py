"""Test API run endpoints."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from core.models import WeatherFile


@pytest.fixture(name="weather_file")
def weather_file_fixture(session: Session) -> WeatherFile:
    """Create a weather file record for testing."""
    weather = WeatherFile(
        id=uuid4(),
        location_name="Test Location",
        city="Test City",
        state="TS",
        country="Test Country",
        climate_zone="1A",
        latitude_deg=0.0,
        longitude_deg=0.0,
        elevation_m=0.0,
        wmo_station="TEST123",
        source="uploaded",
        file_path="weather/test.epw",
        sha256="deadbeef",
        file_size_bytes=0,
        epw_metadata={},
    )
    session.add(weather)
    session.commit()
    session.refresh(weather)
    return weather


def test_list_runs_empty(client: TestClient):
    """Test listing runs when database is empty."""
    response = client.get("/runs")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_create_run(client: TestClient, weather_file: WeatherFile):
    """Test creating a new simulation run."""
    params = {
        "params": {
            "floor_area_m2": 1000.0,
            "window_to_wall_ratio": 0.3,
            "aspect_ratio": 1.5,
            "orientation_deg": 0.0,
            "wall_u_value_w_per_m2_k": 0.5,
            "roof_u_value_w_per_m2_k": 0.3,
            "window_u_value_w_per_m2_k": 2.0,
            "window_shgc": 0.4,
            "hvac_cop": 3.0,
            "ventilation_rate_m3_per_s_per_person": 0.01,
            "weather_file_id": str(weather_file.id),
        }
    }

    response = client.post("/runs", json=params)
    assert response.status_code == 201, response.json()
    data = response.json()
    assert "id" in data
    assert data["status"] == "pending"


def test_get_run_not_found(client: TestClient):
    """Test getting a non-existent run."""
    fake_id = str(uuid4())
    response = client.get(f"/runs/{fake_id}")
    assert response.status_code == 404
