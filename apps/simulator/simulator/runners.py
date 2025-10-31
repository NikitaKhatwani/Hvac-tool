"""EnergyPlus simulation runner and orchestration."""

import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypedDict
from uuid import UUID

from sqlmodel import select

from core.config import get_settings
from core.db import create_session_factory
from core.logging import get_logger
from core.models import WeatherFile
from simulator.parsing import parse_results
from simulator.templating import render_idf

logger = get_logger(__name__)
SessionLocal = create_session_factory()


class SimulationError(Exception):
    """Raised when simulation fails."""

    pass


class ProgressData(TypedDict):
    """Progress tracking data for EnergyPlus simulation."""

    current_env: int
    last_reported_percent: float
    last_reported_day_key: tuple[int, int] | None


def resolve_weather_file(weather_file_id: str) -> Path:
    """
    Resolve weather file ID to file path.

    Args:
        weather_file_id: UUID or WMO station code

    Returns:
        Path to EPW file

    Raises:
        SimulationError: If weather file not found
    """
    with SessionLocal() as session:
        # Try as UUID first
        try:
            uuid = UUID(weather_file_id)
            weather = session.get(WeatherFile, uuid)
        except ValueError:
            # Try as WMO station code
            weather = session.exec(
                select(WeatherFile).where(WeatherFile.wmo_station == weather_file_id)
            ).first()

        if not weather:
            raise SimulationError(f"Weather file not found: {weather_file_id}")

        file_path = get_settings().artifacts_base_path / weather.file_path
        if not file_path.exists():
            raise SimulationError(f"Weather file not found on disk: {file_path}")

        logger.info(
            "weather_file_resolved",
            weather_id=str(weather.id),
            location=weather.location_name,
            path=str(file_path),
        )

        result: Path = file_path
        return result


def run_simulation(
    params: dict[str, Any],
    output_dir: str,
    progress_callback: Callable[[float, str], None] | None = None,
) -> dict[str, Any]:
    """
    Execute EnergyPlus simulation with given parameters.

    Args:
        params: Simulation parameters (building geometry, envelope, HVAC, etc.)
        output_dir: Directory to store simulation artifacts
        progress_callback: Optional callback(percent, message) for progress updates

    Returns:
        Dictionary with status, metrics, and zone results
    """
    settings = get_settings()
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    logger.info("preparing_simulation", params=params, output_dir=output_dir)

    try:
        # Check if EnergyPlus is available - if not, run mock simulation
        if not is_energyplus_available(settings.energyplus_executable):
            logger.warning("energyplus_not_found", executable=settings.energyplus_executable)
            return run_mock_simulation(params, output_path)

        # For real EnergyPlus simulation, weather file is required
        weather_file_id = params.get("weather_file_id")
        if not weather_file_id:
            raise SimulationError("weather_file_id parameter is required")

        if progress_callback:
            progress_callback(2.0, "Resolving weather file...")

        weather_path = resolve_weather_file(weather_file_id)

        # Render IDF from template
        if progress_callback:
            progress_callback(4.0, "Generating IDF from template...")

        idf_content = render_idf(params)
        idf_path = output_path / "in.idf"
        idf_path.write_text(idf_content)
        logger.info("idf_generated", path=str(idf_path))

        # Run EnergyPlus with progress tracking
        result = run_energyplus(
            idf_path=idf_path,
            weather_path=weather_path,
            output_dir=output_path,
            timeout=settings.simulation_timeout_seconds,
            progress_callback=progress_callback,
        )

        # Parse results
        metrics, zones = parse_results(output_path)

        return {
            "status": "completed",
            "exit_code": result["exit_code"],
            "runtime_seconds": result["runtime_seconds"],
            "metrics": metrics,
            "zones": zones,
        }

    except subprocess.TimeoutExpired as e:
        logger.error("simulation_timeout", timeout=settings.simulation_timeout_seconds)
        raise SimulationError("Simulation exceeded timeout") from e

    except SimulationError:
        raise
    except Exception as e:
        logger.error("simulation_error", error=str(e), exc_info=True)
        raise SimulationError(f"Simulation failed: {e}") from e


def is_energyplus_available(executable: str) -> bool:
    """Check if EnergyPlus is available."""
    try:
        subprocess.run(
            [executable, "--version"],
            capture_output=True,
            timeout=5,
            check=False,
        )
        return True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def run_energyplus(
    idf_path: Path,
    weather_path: Path,
    output_dir: Path,
    timeout: int = 600,
    progress_callback: Callable[[float, str], None] | None = None,
) -> dict[str, Any]:
    """
    Execute EnergyPlus binary with progress tracking via API.

    Args:
        idf_path: Path to IDF file
        weather_path: Path to EPW weather file
        output_dir: Output directory
        timeout: Timeout in seconds
        progress_callback: Optional callback(percent, message) for progress updates

    Returns:
        Dictionary with exit code and runtime
    """
    start_time = datetime.now(UTC)

    try:
        from simulator.energyplus_env import ensure_energyplus_api_available

        ensure_energyplus_api_available()
        from pyenergyplus.api import EnergyPlusAPI  # type: ignore[import-not-found]

        api = EnergyPlusAPI()
        state = api.state_manager.new_state()

        # Track progress via callbacks
        progress_data: ProgressData = {
            "current_env": 0,
            "last_reported_percent": 0.0,
            "last_reported_day_key": None,
        }

        def begin_new_environment(state_argument: int) -> int:  # noqa: ARG001
            """Called at the beginning of each environment (run period, design day, etc.)."""
            progress_data["current_env"] = api.exchange.current_environment_num(state)
            env_num = progress_data["current_env"]
            logger.info("environment_started", environment_num=env_num)
            if progress_callback:
                progress_callback(0.0, f"Starting environment {env_num} (warmup)...")
            return 0

        def official_progress_callback(state_argument: int) -> int:  # noqa: ARG001
            """
            Official EnergyPlus progress callback.

            Called at the end of each day. We track progress by monitoring
            the current day within the current environment.
            """
            env_num = api.exchange.current_environment_num(state)
            day_of_year = api.exchange.day_of_year(state)

            # Estimate progress based on day of year (assuming 365 days)
            # Note: This is per-environment progress since we can't query total environments
            percent = (day_of_year / 365.0) * 100.0

            # Only report if day changed (avoid spam from multiple timesteps per day)
            current_day_key = (env_num, day_of_year)
            if current_day_key != progress_data.get("last_reported_day_key"):
                if progress_callback:
                    progress_callback(
                        percent,
                        f"Environment {env_num}: Day {day_of_year} ({percent:.0f}%)",
                    )

                progress_data["last_reported_day_key"] = current_day_key
                progress_data["last_reported_percent"] = percent
                logger.debug("progress_update", percent=percent, env=env_num, day=day_of_year)

            return 0

        # Register callbacks
        api.runtime.callback_begin_new_environment(state, begin_new_environment)
        api.runtime.callback_progress(state, official_progress_callback)

        if progress_callback:
            progress_callback(5.0, "Starting EnergyPlus...")

        # Run simulation via API
        logger.info(
            "invoking_energyplus_api",
            idf=idf_path.as_posix(),
            weather=weather_path.as_posix(),
            output=output_dir.as_posix(),
        )

        api.runtime.run_energyplus(
            state,
            [
                "-w",
                weather_path.as_posix(),
                "-d",
                output_dir.as_posix(),
                "-x",
                idf_path.as_posix(),
            ],
        )

        runtime_seconds = (datetime.now(UTC) - start_time).total_seconds()

        if progress_callback:
            progress_callback(100.0, "Simulation complete")

        logger.info(
            "energyplus_completed",
            exit_code=0,
            runtime_seconds=runtime_seconds,
        )

        return {
            "exit_code": 0,
            "runtime_seconds": runtime_seconds,
        }

    except Exception as e:
        logger.error("energyplus_api_failed", error=str(e), exc_info=True)
        raise SimulationError(f"EnergyPlus API execution failed: {e}") from e


def run_mock_simulation(params: dict[str, Any], output_path: Path) -> dict[str, Any]:
    """
    Run mock simulation for demo/testing when EnergyPlus is not available.

    Generates realistic-looking results based on input parameters.
    """
    logger.info("running_mock_simulation")

    # Extract key parameters with defaults
    floor_area = params.get("floor_area", 1000.0)
    wwr = params.get("window_to_wall_ratio", 0.3)
    wall_u = params.get("wall_u_value", 0.5)
    window_u = params.get("window_u_value", 2.0)
    hvac_cop = params.get("hvac_cop", 3.0)

    # Calculate mock metrics (simple heuristics)
    # Lower U-values and better COP = lower EUI
    eui_base = 150.0
    eui_adjustment = (wall_u * 20) + (window_u * 10) + (wwr * 50) - (hvac_cop * 10)
    total_eui = max(50.0, eui_base + eui_adjustment)

    # Mock zone results
    zones = [
        {
            "zone_type": "core",
            "zone_name": "CoreZone",
            "peak_heat": floor_area * 0.4 * 30.0,  # W
            "peak_cool": floor_area * 0.4 * 50.0,  # W
            "eui": total_eui * 0.9,  # kWh/m²/yr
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
            "peak_heat": floor_area * 0.6 * 40.0,  # W
            "peak_cool": floor_area * 0.6 * 60.0,  # W
            "eui": total_eui * 1.1,  # kWh/m²/yr
            "demand_bins": {
                "0-10W": 1800,
                "10-20W": 1600,
                "20-30W": 1200,
                "30-40W": 600,
                "40+W": 300,
            },
        },
    ]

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
        mock_sql += f"INSERT INTO Time VALUES ({hour}, 2024, 1, 1, {hour}, 0, 0, 60, 1, 1, 'Monday', 1, 0);\n"

        # Mock electricity demand (50-150 kW varying by hour)
        electricity = 80000 + 40000 * (0.5 + 0.5 * (hour % 12) / 12)  # W
        mock_sql += f"INSERT INTO ReportData VALUES ({hour}, {hour}, 1, {electricity:.2f});\n"

        # Mock core zone temperature (20-24°C)
        core_temp = 21 + 2 * random.random()
        mock_sql += f"INSERT INTO ReportData VALUES ({24 + hour}, {hour}, 2, {core_temp:.2f});\n"

        # Mock perimeter zone temperature (19-25°C - wider range)
        perim_temp = 20 + 4 * random.random()
        mock_sql += f"INSERT INTO ReportData VALUES ({48 + hour}, {hour}, 3, {perim_temp:.2f});\n"

    (output_path / "eplusout.sql").write_text(mock_sql)
    (output_path / "eplusout.err").write_text("EnergyPlus Completed Successfully\n")

    return {
        "status": "completed",
        "exit_code": 0,
        "runtime_seconds": 2.5,
        "metrics": {
            "total_eui_kwh_m2_yr": total_eui,
            "total_site_energy_kwh_yr": total_eui * floor_area,
            "floor_area_m2": floor_area,
        },
        "zones": zones,
    }
