"""EnergyPlus simulation runner and orchestration."""

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypedDict
from uuid import UUID

from sqlmodel import select

from core.config import get_settings
from core.db import create_session_factory
from core.dto import SimulationParams
from core.exceptions import CancellationError, SimulationError
from core.logging import get_logger
from core.models import WeatherFile
from simulator.ddy_injector import DDYInjectionError, get_default_design_days, inject_design_days
from simulator.parsing import parse_results
from simulator.templating import render_idf

logger = get_logger(__name__)
SessionLocal = create_session_factory()


class ProgressData(TypedDict):
    """Progress tracking data for EnergyPlus simulation."""

    current_env: int
    last_reported_percent: float
    last_reported_day_key: tuple[int, int] | None


@dataclass
class WeatherFilePaths:
    """Resolved paths for weather files (EPW and optionally DDY)."""

    epw_path: Path
    ddy_path: Path | None = None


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
    paths = resolve_weather_files(weather_file_id)
    return paths.epw_path


def resolve_weather_files(weather_file_id: str) -> WeatherFilePaths:
    """
    Resolve weather file ID to file paths (EPW and DDY).

    Supports multiple identifier formats:
        - UUID: Direct lookup by primary key (e.g., "a1b2c3d4-...")
        - WMO station code: e.g., "725300" (errors if multiple variants exist)
        - Qualified WMO: e.g., "725300:TMY3" (lookup by WMO + TMY type)

    Args:
        weather_file_id: UUID, WMO station code, or qualified WMO:tmy_type

    Returns:
        WeatherFilePaths with paths to EPW and optionally DDY file

    Raises:
        SimulationError: If weather file not found or multiple variants exist
    """
    with SessionLocal() as session:
        weather: WeatherFile | None = None

        # Try as UUID first
        try:
            uuid = UUID(weather_file_id)
            weather = session.get(WeatherFile, uuid)
            if weather:
                return _build_weather_paths(weather)
        except ValueError:
            pass  # Not a UUID, continue with other formats

        # Try qualified WMO format: "725300:TMY3"
        if ":" in weather_file_id:
            wmo_part, tmy_type_part = weather_file_id.split(":", 1)
            weather = session.exec(
                select(WeatherFile).where(
                    WeatherFile.wmo_station == wmo_part,
                    WeatherFile.tmy_type == tmy_type_part,
                )
            ).first()
            if weather:
                return _build_weather_paths(weather)
            raise SimulationError(
                f"Weather file not found for WMO {wmo_part} with TMY type {tmy_type_part}"
            )

        # Plain WMO station code - check for multiple variants
        weather_records = session.exec(
            select(WeatherFile).where(WeatherFile.wmo_station == weather_file_id)
        ).all()

        if len(weather_records) == 0:
            raise SimulationError(f"Weather file not found: {weather_file_id}")

        if len(weather_records) > 1:
            variants = [
                f"{w.tmy_type or 'unknown'}" + (f"-{w.tmy_years}" if w.tmy_years else "")
                for w in weather_records
            ]
            raise SimulationError(
                f"Multiple weather file variants exist for WMO {weather_file_id}: "
                f"{', '.join(variants)}. Please specify by UUID or use qualified format "
                f"(e.g., '{weather_file_id}:{weather_records[0].tmy_type}')."
            )

        return _build_weather_paths(weather_records[0])


def _build_weather_paths(weather: WeatherFile) -> WeatherFilePaths:
    """Build WeatherFilePaths from a WeatherFile record."""
    epw_path = get_settings().artifacts_base_path / weather.file_path
    if not epw_path.exists():
        raise SimulationError(f"Weather file not found on disk: {epw_path}")

    # Check for corresponding DDY file
    ddy_path = epw_path.with_suffix(".ddy")
    if not ddy_path.exists():
        ddy_path = None
        logger.warning(
            "ddy_file_not_found",
            weather_id=str(weather.id),
            expected_path=str(epw_path.with_suffix(".ddy")),
        )

    logger.info(
        "weather_files_resolved",
        weather_id=str(weather.id),
        location=weather.location_name,
        epw_path=str(epw_path),
        ddy_path=str(ddy_path) if ddy_path else None,
    )

    return WeatherFilePaths(epw_path=epw_path, ddy_path=ddy_path)


def run_simulation(
    params: SimulationParams,
    output_dir: str,
    progress_callback: Callable[[float, str], None] | None = None,
    cancellation_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """
    Execute EnergyPlus simulation with given parameters.

    Args:
        params: Simulation parameters including space_type_params
        output_dir: Directory to store simulation artifacts
        progress_callback: Optional callback(percent, message) for progress updates
        cancellation_check: Optional callback() -> bool to check if cancellation requested

    Returns:
        Dictionary with status, metrics, and zone results

    Raises:
        CancellationError: If cancellation is requested during execution
    """
    settings = get_settings()
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    logger.info("preparing_simulation", params=params.model_dump(), output_dir=output_dir)

    try:
        # Check for cancellation before starting
        if cancellation_check and cancellation_check():
            raise CancellationError("Simulation cancelled before execution")

        if progress_callback:
            progress_callback(2.0, "Resolving weather file...")

        if cancellation_check and cancellation_check():
            raise CancellationError("Simulation cancelled during setup")

        weather_paths = resolve_weather_files(params.weather_file_id)
        weather_path = weather_paths.epw_path

        # Render IDF from template
        if progress_callback:
            progress_callback(4.0, "Generating IDF from template...")

        if cancellation_check and cancellation_check():
            raise CancellationError("Simulation cancelled during IDF generation")

        idf_content = render_idf(params, template_name=params.template_name)
        idf_path = output_path / "in.idf"
        idf_path.write_text(idf_content)
        logger.info("idf_generated", path=str(idf_path), template=params.template_name)

        # Inject design days from DDY file
        if progress_callback:
            progress_callback(5.0, "Injecting design days...")

        if cancellation_check and cancellation_check():
            raise CancellationError("Simulation cancelled during design day injection")

        if weather_paths.ddy_path:
            # Get design day selections from params, or use defaults
            heating_design_days = params.heating_design_days
            cooling_design_days = params.cooling_design_days

            if heating_design_days is None or cooling_design_days is None:
                defaults = get_default_design_days()
                heating_design_days = heating_design_days or defaults.heating
                cooling_design_days = cooling_design_days or defaults.cooling

            try:
                inject_design_days(
                    idf_path=idf_path,
                    ddy_path=weather_paths.ddy_path,
                    heating_design_days=heating_design_days,
                    cooling_design_days=cooling_design_days,
                )
                logger.info(
                    "design_days_injected",
                    heating=heating_design_days,
                    cooling=cooling_design_days,
                )
            except DDYInjectionError as e:
                logger.warning("design_day_injection_failed", error=str(e))
                # Continue without design days if injection fails
        else:
            logger.info("skipping_design_day_injection", reason="no_ddy_file")

        # Validate IDF for required output variables
        if progress_callback:
            progress_callback(6.0, "Validating IDF...")

        if cancellation_check and cancellation_check():
            raise CancellationError("Simulation cancelled during validation")

        from simulator.validation import validate_and_raise

        validate_and_raise(idf_path)  # Validates all features
        logger.info("idf_validation_passed", path=str(idf_path))

        # Run EnergyPlus with progress tracking and cancellation support
        result = run_energyplus(
            idf_path=idf_path,
            weather_path=weather_path,
            output_dir=output_path,
            timeout=settings.simulation_timeout_seconds,
            progress_callback=progress_callback,
            cancellation_check=cancellation_check,
        )

        # Parse results with progress reporting
        if progress_callback:
            progress_callback(95.0, "Parsing simulation results...")

        metrics, zones = parse_results(output_path, progress_callback=progress_callback)

        if progress_callback:
            progress_callback(100.0, "Simulation complete")

        return {
            "status": "completed",
            "exit_code": result["exit_code"],
            "runtime_seconds": result["runtime_seconds"],
            "metrics": metrics,
            "zones": zones,
        }

    except CancellationError:
        # Re-raise cancellation errors without wrapping
        logger.info("simulation_cancelled_in_run_simulation")
        raise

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
        subprocess.run(  # noqa: S603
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
    cancellation_check: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """
    Execute EnergyPlus binary with progress tracking via API.

    Args:
        idf_path: Path to IDF file
        weather_path: Path to EPW weather file
        output_dir: Output directory
        timeout: Timeout in seconds
        progress_callback: Optional callback(percent, message) for progress updates
        cancellation_check: Optional callback() -> bool to check if cancellation requested

    Returns:
        Dictionary with exit code and runtime

    Raises:
        CancellationError: If cancellation is requested during execution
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
            # Check for cancellation and gracefully stop simulation
            if cancellation_check and cancellation_check():
                logger.info("cancellation_detected_in_begin_environment")
                api.runtime.stop_simulation(state)
                return 0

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
            # Check for cancellation and gracefully stop simulation
            if cancellation_check and cancellation_check():
                logger.info("cancellation_detected_in_progress_callback")
                api.runtime.stop_simulation(state)
                return 0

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

        # Check if simulation was cancelled (stop_simulation was called in callbacks)
        if cancellation_check and cancellation_check():
            logger.info("cancellation_detected_after_energyplus_return")
            raise CancellationError("Simulation cancelled by user")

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

    except CancellationError:
        # Re-raise cancellation errors without wrapping
        logger.info("cancellation_detected_in_run_energyplus")
        raise

    except Exception as e:
        logger.error("energyplus_api_failed", error=str(e), exc_info=True)
        raise SimulationError(f"EnergyPlus API execution failed: {e}") from e
