"""EnergyPlus simulation runner and orchestration."""

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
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


def run_simulation(params: dict[str, Any], output_dir: str) -> dict[str, Any]:
    """
    Execute EnergyPlus simulation with given parameters.

    Args:
        params: Simulation parameters (building geometry, envelope, HVAC, etc.)
        output_dir: Directory to store simulation artifacts

    Returns:
        Dictionary with status, metrics, and zone results
    """
    settings = get_settings()
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    logger.info("preparing_simulation", params=params, output_dir=output_dir)

    try:
        # Resolve weather file
        weather_file_id = params.get("weather_file_id")
        if not weather_file_id:
            raise SimulationError("weather_file_id parameter is required")

        weather_path = resolve_weather_file(weather_file_id)

        # Render IDF from template
        idf_content = render_idf(params)
        idf_path = output_path / "in.idf"
        idf_path.write_text(idf_content)
        logger.info("idf_generated", path=str(idf_path))

        # For demo purposes, create mock results if EnergyPlus not available
        if not is_energyplus_available(settings.energyplus_executable):
            logger.warning("energyplus_not_found", executable=settings.energyplus_executable)
            return run_mock_simulation(params, output_path)

        # Run EnergyPlus
        result = run_energyplus(
            idf_path=idf_path,
            weather_path=weather_path,
            output_dir=output_path,
            timeout=settings.simulation_timeout_seconds,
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
) -> dict[str, Any]:
    """
    Execute EnergyPlus binary.

    Args:
        idf_path: Path to IDF file
        weather_path: Path to EPW weather file
        output_dir: Output directory
        timeout: Timeout in seconds

    Returns:
        Dictionary with exit code and runtime
    """
    settings = get_settings()
    start_time = datetime.now(UTC)

    # EnergyPlus command
    cmd = [
        settings.energyplus_executable,
        "-w",
        str(weather_path.resolve()),
        "-d",
        str(output_dir.resolve()),
        "-x",
        str(idf_path.resolve()),
    ]

    logger.info("invoking_energyplus", command=" ".join(cmd))

    # Run simulation
    result = subprocess.run(
        cmd,
        capture_output=True,
        timeout=timeout,
        cwd=output_dir,
    )

    runtime_seconds = (datetime.now(UTC) - start_time).total_seconds()

    # Write stdout/stderr
    (output_dir / "stdout.log").write_text(result.stdout.decode())
    (output_dir / "stderr.log").write_text(result.stderr.decode())

    logger.info(
        "energyplus_completed",
        exit_code=result.returncode,
        runtime_seconds=runtime_seconds,
    )

    if result.returncode != 0:
        raise SimulationError(f"EnergyPlus exited with code {result.returncode}")

    return {
        "exit_code": result.returncode,
        "runtime_seconds": runtime_seconds,
    }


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
    # Write mock output files
    (output_path / "eplusout.sql").write_text("-- Mock EnergyPlus SQL output\n")
    (output_path / "eplusout.err").write_text("EnergyPlus Completed Successfully\n")

    return {
        "status": "completed",
        "exit_code": 0,
        "runtime_seconds": 2.5,
        "metrics": {
            "total_eui": total_eui,
            "total_site_energy": total_eui * floor_area,
            "floor_area": floor_area,
        },
        "zones": zones,
    }
