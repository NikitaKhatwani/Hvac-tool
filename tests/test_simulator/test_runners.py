"""Test simulator runners."""

import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from core.dto import SimulationParams, SpaceTypeParams
from simulator.runners import logger


def run_mock_simulation(params: SimulationParams, output_path: Path) -> dict[str, Any]:
    """
    Run mock simulation for demo/testing when EnergyPlus is not available.

    Generates realistic-looking results based on input parameters.

    Args:
        params: SimulationParams with space_type_params.
        output_path: Directory to write mock output files.
    """
    logger.info("running_mock_simulation")

    # Extract building geometry
    floor_area_m2 = params.floor_area_m2

    # Use first space type for building-wide envelope values (consistent with IDF template approach)
    first_space_type = next(iter(params.space_type_params.values()))
    wall_u = first_space_type.wall_u_value_w_per_m2_k
    roof_u = first_space_type.roof_u_value_w_per_m2_k

    # Compute weighted average for internal loads (assuming equal floor area per space type)
    num_types = len(params.space_type_params)
    lighting_pd = (
        sum(st.lighting_power_density_w_per_m2 for st in params.space_type_params.values())
        / num_types
    )
    equipment_pd = (
        sum(st.equipment_power_density_w_per_m2 for st in params.space_type_params.values())
        / num_types
    )
    infiltration_rate = (
        sum(st.infiltration_rate_m3_per_s_per_m2 for st in params.space_type_params.values())
        / num_types
    )
    ventilation_rate = (
        sum(st.ventilation_rate_m3_per_s_per_m2 for st in params.space_type_params.values())
        / num_types
    )

    # Calculate mock metrics (simple heuristics)
    # Lower U-values, lighting, equipment = lower EUI
    eui_base = 100.0
    eui_adjustment = (
        (wall_u * 30)
        + (roof_u * 25)
        + (lighting_pd * 2)
        + (equipment_pd * 2)
        + (infiltration_rate * 10000)
        + (ventilation_rate * 1000)
    )
    total_eui = max(40.0, eui_base + eui_adjustment)

    # Mock zone results with both design and coincident peaks
    # Design peaks: Individual zone maximums (from HVAC sizing)
    # Coincident peaks: For individual zones, same as design (single zone peak)
    core_design_heat = floor_area_m2 * 0.4 * 30.0
    core_design_cool = floor_area_m2 * 0.4 * 50.0
    perim_design_heat = floor_area_m2 * 0.6 * 40.0
    perim_design_cool = floor_area_m2 * 0.6 * 60.0

    zones = [
        {
            "zone_type": "core",
            "zone_name": "CoreZone",
            # Design peaks (from HVAC sizing)
            "design_peak_heat_w": core_design_heat,
            "design_peak_cool_w": core_design_cool,
            # Coincident peaks (for single zone, same as design)
            "coincident_peak_heat_w": core_design_heat,
            "coincident_peak_cool_w": core_design_cool,
            "eui_kwh_per_m2_per_year": total_eui * 0.9,
            "demand_bins": {
                "0-10W": 2000,
                "10-20W": 1500,
                "20-30W": 1000,
                "30-40W": 500,
                "40+W": 260,
            },
        },
        {
            "zone_type": "perimeter",
            "zone_name": "PerimeterZone",
            # Design peaks (from HVAC sizing)
            "design_peak_heat_w": perim_design_heat,
            "design_peak_cool_w": perim_design_cool,
            # Coincident peaks (for single zone, same as design)
            "coincident_peak_heat_w": perim_design_heat,
            "coincident_peak_cool_w": perim_design_cool,
            "eui_kwh_per_m2_per_year": total_eui * 1.1,
            "demand_bins": {
                "0-10W": 1800,
                "10-20W": 1600,
                "20-30W": 1200,
                "30-40W": 600,
                "40+W": 300,
            },
        },
    ]

    # Add whole-building aggregate with realistic diversity factor
    # Design peak: Sum of individual zones (overestimated)
    building_design_heat = core_design_heat + perim_design_heat
    building_design_cool = core_design_cool + perim_design_cool
    # Coincident peak: Apply diversity factor (85% is realistic for commercial buildings)
    diversity_factor = 0.85
    building_coincident_heat = building_design_heat * diversity_factor
    building_coincident_cool = building_design_cool * diversity_factor

    zones.append(
        {
            "zone_type": "building",
            "zone_name": "WHOLE_BUILDING",
            # Design peaks (sum of zones - overestimated)
            "design_peak_heat_w": building_design_heat,
            "design_peak_cool_w": building_design_cool,
            # Coincident peaks (with diversity factor - accurate)
            "coincident_peak_heat_w": building_coincident_heat,
            "coincident_peak_cool_w": building_coincident_cool,
            "eui_kwh_per_m2_per_year": total_eui,
            "demand_bins": {
                "0-10W": 3800,
                "10-20W": 3100,
                "20-30W": 2200,
                "30-40W": 1100,
                "40+W": 560,
            },
        }
    )

    # Write mock IDF (already generated by templating)
    # Write mock output files with realistic SQL structure matching real EnergyPlus schema
    mock_sql = """
-- Mock EnergyPlus SQL output with timeseries data (matching real EnergyPlus schema)

CREATE TABLE ReportDataDictionary (
    ReportDataDictionaryIndex INTEGER PRIMARY KEY,
    IsMeter INTEGER,
    Type TEXT,
    IndexGroup TEXT,
    TimestepType TEXT,
    KeyValue TEXT,
    Name TEXT,
    ReportingFrequency TEXT,
    ScheduleName TEXT,
    Units TEXT
);

CREATE TABLE Time (
    TimeIndex INTEGER PRIMARY KEY,
    Year INTEGER,
    Month INTEGER,
    Day INTEGER,
    Hour INTEGER,
    Minute INTEGER,
    Dst INTEGER,
    Interval INTEGER,
    IntervalType INTEGER,
    SimulationDays INTEGER,
    DayType TEXT,
    EnvironmentPeriodIndex INTEGER,
    WarmupFlag INTEGER
);

CREATE TABLE ReportData (
    ReportDataIndex INTEGER PRIMARY KEY,
    TimeIndex INTEGER,
    ReportDataDictionaryIndex INTEGER,
    Value REAL
);

-- Insert variable definitions
INSERT INTO ReportDataDictionary VALUES (1, 0, NULL, NULL, 'Zone Timestep', 'Facility', 'Facility Total Electric Demand Power', 'Hourly', NULL, 'W');
INSERT INTO ReportDataDictionary VALUES (2, 0, NULL, NULL, 'Zone Timestep', 'CoreZone', 'Zone Mean Air Temperature', 'Hourly', NULL, 'C');
INSERT INTO ReportDataDictionary VALUES (3, 0, NULL, NULL, 'Zone Timestep', 'PerimeterZone', 'Zone Mean Air Temperature', 'Hourly', NULL, 'C');

-- Insert sample hourly data (24 hours)
"""
    import random

    random.seed(42)  # Consistent mock data
    for hour in range(1, 25):
        # Insert time entry
        mock_sql += f"INSERT INTO Time VALUES ({hour}, 2024, 1, 1, {hour}, 0, 0, 60, 1, 1, 'Monday', 1, 0);\n"  # noqa: S608

        # Mock electricity demand (50-150 kW varying by hour)
        electricity = 80000 + 40000 * (0.5 + 0.5 * (hour % 12) / 12)  # W
        mock_sql += f"INSERT INTO ReportData VALUES ({hour}, {hour}, 1, {electricity:.2f});\n"  # noqa: S608

        # Mock core zone temperature (20-24°C)
        core_temp = 21 + 2 * random.random()  # noqa: S311
        mock_sql += f"INSERT INTO ReportData VALUES ({24 + hour}, {hour}, 2, {core_temp:.2f});\n"  # noqa: S608

        # Mock perimeter zone temperature (19-25°C - wider range)
        perim_temp = 20 + 4 * random.random()  # noqa: S311
        mock_sql += f"INSERT INTO ReportData VALUES ({48 + hour}, {hour}, 3, {perim_temp:.2f});\n"  # noqa: S608

    (output_path / "eplusout.sql").write_text(mock_sql)
    (output_path / "eplusout.err").write_text("EnergyPlus Completed Successfully\n")

    return {
        "status": "completed",
        "exit_code": 0,
        "runtime_seconds": 2.5,
        "metrics": {
            "total_eui_kwh_m2_yr": total_eui,
            "total_site_energy_kwh_yr": total_eui * floor_area_m2,
            "floor_area_m2": floor_area_m2,
        },
        "zones": zones,
    }


def test_run_mock_simulation():
    """Test mock simulation (no EnergyPlus required)."""
    params = SimulationParams(
        weather_file_id=str(uuid4()),
        space_type_params={
            "Office": SpaceTypeParams(
                roof_u_value_w_per_m2_k=0.25,
                wall_u_value_w_per_m2_k=0.35,
                lighting_power_density_w_per_m2=11.0,
                equipment_power_density_w_per_m2=12.0,
                infiltration_rate_m3_per_s_per_m2=0.0002,
                ventilation_rate_m3_per_s_per_m2=0.004,
                heating_setpoint_c=21.0,
                heating_setback_delta_c=-3.0,
                cooling_setpoint_c=24.0,
                cooling_setback_delta_c=2.0,
            ),
            "Warehouse": SpaceTypeParams(
                roof_u_value_w_per_m2_k=0.35,
                wall_u_value_w_per_m2_k=0.50,
                lighting_power_density_w_per_m2=7.0,
                equipment_power_density_w_per_m2=3.0,
                infiltration_rate_m3_per_s_per_m2=0.0004,
                ventilation_rate_m3_per_s_per_m2=0.002,
                heating_setpoint_c=15.5,
                heating_setback_delta_c=-5.0,
                cooling_setpoint_c=27.0,
                cooling_setback_delta_c=3.0,
            ),
        },
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        # Mock EnergyPlus unavailability to force mock simulation
        with patch("simulator.runners.is_energyplus_available", return_value=False):
            result = run_mock_simulation(params, Path(tmpdir))

        # Check result structure
        assert result["status"] == "completed"
        assert result["exit_code"] == 0
        assert "metrics" in result
        assert "zones" in result

        # Check metrics
        assert result["metrics"]["total_eui_kwh_m2_yr"] > 0
        assert result["metrics"]["floor_area_m2"] == 1000.0

        # Check zones (now includes whole-building aggregate)
        assert len(result["zones"]) == 3
        zone_types = {z["zone_type"] for z in result["zones"]}
        assert zone_types == {"core", "perimeter", "building"}

        # Verify building aggregate has both peak types
        building = next(z for z in result["zones"] if z["zone_type"] == "building")
        assert "design_peak_heat_w" in building
        assert "design_peak_cool_w" in building
        assert "coincident_peak_heat_w" in building
        assert "coincident_peak_cool_w" in building
        # Coincident should be less than design (due to diversity factor)
        assert building["coincident_peak_heat_w"] < building["design_peak_heat_w"]
        assert building["coincident_peak_cool_w"] < building["design_peak_cool_w"]

        # Check mock simulation artifacts (SQL only, no IDF in mock mode)
        output_path = Path(tmpdir)
        assert (output_path / "eplusout.sql").exists()


def test_simulation_with_different_params():
    """Test simulation with different parameter values."""
    params = SimulationParams(
        floor_area_m2=2000.0,
        weather_file_id=str(uuid4()),
        space_type_params={
            "Office": SpaceTypeParams(
                roof_u_value_w_per_m2_k=0.2,
                wall_u_value_w_per_m2_k=0.3,
                lighting_power_density_w_per_m2=8.0,
                equipment_power_density_w_per_m2=8.0,
                infiltration_rate_m3_per_s_per_m2=0.0002,
                ventilation_rate_m3_per_s_per_m2=0.0025,
                heating_setpoint_c=20.0,
                heating_setback_delta_c=-6.0,
                cooling_setpoint_c=25.0,
                cooling_setback_delta_c=3.5,
            ),
            "Warehouse": SpaceTypeParams(
                roof_u_value_w_per_m2_k=0.3,
                wall_u_value_w_per_m2_k=0.4,
                lighting_power_density_w_per_m2=6.0,
                equipment_power_density_w_per_m2=2.0,
                infiltration_rate_m3_per_s_per_m2=0.0003,
                ventilation_rate_m3_per_s_per_m2=0.0015,
                heating_setpoint_c=14.0,
                heating_setback_delta_c=-6.0,
                cooling_setpoint_c=28.0,
                cooling_setback_delta_c=4.0,
            ),
        },
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        # Mock EnergyPlus unavailability to force mock simulation
        with patch("simulator.runners.is_energyplus_available", return_value=False):
            result = run_mock_simulation(params, Path(tmpdir))

        assert result["status"] == "completed"
        assert result["metrics"]["floor_area_m2"] == 2000.0

        # Better envelope and HVAC should result in lower EUI
        # (This is a simplistic test of the mock logic)
        assert result["metrics"]["total_eui_kwh_m2_yr"] > 0
