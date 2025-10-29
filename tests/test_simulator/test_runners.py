"""Test simulator runners."""

import tempfile
from pathlib import Path

from simulator.runners import run_simulation


def test_run_mock_simulation():
    """Test mock simulation (no EnergyPlus required)."""
    params = {
        "floor_area": 1000.0,
        "window_to_wall_ratio": 0.3,
        "wall_u_value": 0.5,
        "window_u_value": 2.0,
        "window_shgc": 0.4,
        "hvac_cop": 3.0,
        "orientation": 0.0,
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        result = run_simulation(params, tmpdir)

        # Check result structure
        assert result["status"] == "completed"
        assert result["exit_code"] == 0
        assert "metrics" in result
        assert "zones" in result

        # Check metrics
        assert result["metrics"]["total_eui"] > 0
        assert result["metrics"]["floor_area"] == 1000.0

        # Check zones
        assert len(result["zones"]) == 2
        zone_types = {z["zone_type"] for z in result["zones"]}
        assert zone_types == {"core", "perimeter"}

        # Check artifacts were created
        output_path = Path(tmpdir)
        assert (output_path / "in.idf").exists()
        assert (output_path / "eplusout.sql").exists()


def test_simulation_with_different_params():
    """Test simulation with different parameter values."""
    params = {
        "floor_area": 2000.0,
        "window_to_wall_ratio": 0.5,
        "wall_u_value": 0.3,
        "window_u_value": 1.5,
        "window_shgc": 0.3,
        "hvac_cop": 4.0,
        "orientation": 90.0,
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        result = run_simulation(params, tmpdir)

        assert result["status"] == "completed"
        assert result["metrics"]["floor_area"] == 2000.0

        # Better envelope and HVAC should result in lower EUI
        # (This is a simplistic test of the mock logic)
        assert result["metrics"]["total_eui"] > 0
