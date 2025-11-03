"""Test API run endpoints."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from core.db import SessionLocal, init_db
from core.models import WeatherFile

client = TestClient(app)


def ensure_weather_file() -> str:
    """Create or fetch a weather file record for testing."""
    init_db()
    with SessionLocal() as session:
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
        return str(weather.id)


def test_list_runs_empty():
    """Test listing runs when database is empty."""
    response = client.get("/runs")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_create_run():
    """Test creating a new simulation run."""
    weather_id = ensure_weather_file()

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
            "weather_file_id": weather_id,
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
