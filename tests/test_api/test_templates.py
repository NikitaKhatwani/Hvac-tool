"""Tests for template API endpoints."""

from fastapi.testclient import TestClient


def test_get_template_metadata(client: TestClient):
    """Test getting template metadata."""
    response = client.get("/templates/AMZL_v0/metadata")
    assert response.status_code == 200

    data = response.json()
    assert data["template_name"] == "AMZL_v0"
    assert "Office" in data["space_types"]
    assert "Warehouse" in data["space_types"]
    assert "default_params" in data
    assert "Office" in data["default_params"]
    assert "Warehouse" in data["default_params"]

    # Check Office defaults have all required fields
    office_params = data["default_params"]["Office"]
    assert "roof_u_value_w_per_m2_k" in office_params
    assert "wall_u_value_w_per_m2_k" in office_params
    assert "lighting_power_density_w_per_m2" in office_params
    assert "heating_setpoint_c" in office_params


def test_get_template_metadata_not_found(client: TestClient):
    """Test getting metadata for non-existent template."""
    response = client.get("/templates/nonexistent/metadata")
    assert response.status_code == 404


def test_get_template_space_types(client: TestClient):
    """Test getting space types for a template."""
    response = client.get("/templates/AMZL_v0/space-types")
    assert response.status_code == 200

    data = response.json()
    assert isinstance(data, list)
    assert "Office" in data
    assert "Warehouse" in data


def test_get_template_space_types_not_found(client: TestClient):
    """Test getting space types for non-existent template."""
    response = client.get("/templates/nonexistent/space-types")
    assert response.status_code == 404


def test_get_space_type_defaults(client: TestClient):
    """Test getting default params for a specific space type."""
    response = client.get("/templates/AMZL_v0/space-types/Office/defaults")
    assert response.status_code == 200

    data = response.json()
    assert "roof_u_value_w_per_m2_k" in data
    assert "wall_u_value_w_per_m2_k" in data
    assert "lighting_power_density_w_per_m2" in data
    assert "equipment_power_density_w_per_m2" in data
    assert "infiltration_rate_m3_per_s_per_m2" in data
    assert "ventilation_rate_m3_per_s_per_m2" in data
    assert "heating_setpoint_c" in data
    assert "heating_setback_delta_c" in data
    assert "cooling_setpoint_c" in data
    assert "cooling_setback_delta_c" in data


def test_get_space_type_defaults_not_found(client: TestClient):
    """Test getting defaults for non-existent space type."""
    response = client.get("/templates/AMZL_v0/space-types/NonExistent/defaults")
    assert response.status_code == 404
