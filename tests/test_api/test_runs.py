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
    """Test creating a new simulation run with space_type_params."""
    params = {
        "params": {
            "weather_file_id": str(weather_file.id),
            "space_type_params": {
                "Office": {
                    "roof_u_value_w_per_m2_k": 0.3,
                    "wall_u_value_w_per_m2_k": 0.5,
                    "lighting_power_density_w_per_m2": 10.0,
                    "equipment_power_density_w_per_m2": 10.0,
                    "infiltration_rate_m3_per_s_per_m2": 0.0003,
                    "ventilation_rate_m3_per_s_per_m2": 0.003,
                    "heating_setpoint_c": 21.0,
                    "heating_setback_delta_c": -5.0,
                    "cooling_setpoint_c": 24.0,
                    "cooling_setback_delta_c": 3.0,
                },
                "Warehouse": {
                    "roof_u_value_w_per_m2_k": 0.3,
                    "wall_u_value_w_per_m2_k": 0.5,
                    "lighting_power_density_w_per_m2": 8.0,
                    "equipment_power_density_w_per_m2": 5.0,
                    "infiltration_rate_m3_per_s_per_m2": 0.0003,
                    "ventilation_rate_m3_per_s_per_m2": 0.002,
                    "heating_setpoint_c": 18.0,
                    "heating_setback_delta_c": -5.0,
                    "cooling_setpoint_c": 26.0,
                    "cooling_setback_delta_c": 3.0,
                },
            },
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
