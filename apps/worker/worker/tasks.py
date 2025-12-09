"""Celery tasks for EnergyPlus simulations."""

import hashlib
import signal
import subprocess
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from celery import Task
from sqlmodel import select
from tenacity import retry, stop_after_attempt, wait_exponential

from core.config import get_settings
from core.db import create_session_factory
from core.dto import SimulationParams
from core.exceptions import CancellationError
from core.logging import get_logger
from core.models import Artifact, Run, ZoneResult
from worker.celery_app import app

logger = get_logger(__name__)
SessionLocal = create_session_factory()


class DBTask(Task):  # type: ignore[type-arg]
    """Base task with database session management."""

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        """Execute task with database session."""
        with SessionLocal() as session:
            self.session = session
            return super().__call__(*args, **kwargs)


@app.task(base=DBTask, bind=True, name="worker.tasks.simulate_energyplus")
def simulate_energyplus(self: DBTask, run_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Execute EnergyPlus simulation and store results."""
    logger.info("simulation_started", run_id=run_id)
    start_time = datetime.now(UTC)

    # Set up cancellation flag and signal handler
    cancellation_flag = threading.Event()

    def signal_handler(signum: int, frame: Any) -> None:
        """Handle SIGTERM by setting cancellation flag."""
        logger.info("cancellation_signal_received", run_id=run_id, signal=signum)
        cancellation_flag.set()

    # Register SIGTERM handler
    original_handler = signal.signal(signal.SIGTERM, signal_handler)

    try:
        # Get run from database
        run = self.session.get(Run, UUID(run_id))
        if not run:
            raise ValueError(f"Run {run_id} not found")

        # Check if already cancelled before starting
        if run.status == "cancelling":
            raise CancellationError("Simulation cancelled before execution")

        # Update status
        run.status = "running"
        self.session.commit()

        # Initialize progress tracking
        self.update_state(
            state="STARTED",
            meta={
                "current": 0,
                "total": 100,
                "status": "Preparing simulation...",
            },
        )

        # Prepare output directory under artifacts/runs/{run_id}
        output_dir = get_run_artifact_dir(run_id)
        output_dir.mkdir(parents=True, exist_ok=True)

        # Import simulator here to avoid circular dependencies
        from simulator.runners import run_simulation

        # Define progress callback for live updates
        def progress_callback(percent: float, message: str) -> None:
            """Update Celery task progress state and check for cancellation."""
            # Check for cancellation signal
            if cancellation_flag.is_set():
                raise CancellationError("Simulation cancelled by user")

            self.update_state(
                state="STARTED",
                meta={
                    "current": int(percent),
                    "total": 100,
                    "status": message,
                },
            )
            logger.debug("progress_update", run_id=run_id, percent=percent, message=message)

        # Define cancellation check function
        def check_cancellation() -> bool:
            """Check if cancellation has been requested."""
            return cancellation_flag.is_set()

        # Convert dict to SimulationParams for type safety
        simulation_params = SimulationParams(**params)

        # Execute simulation with progress tracking and cancellation support
        logger.info("invoking_simulator", run_id=run_id, params=params)
        result = run_simulation(
            simulation_params,
            str(output_dir),
            progress_callback=progress_callback,
            cancellation_check=check_cancellation,
        )

        # Store artifacts
        store_artifacts(self.session, run, output_dir)

        # Parse and store zone results
        store_zone_results(self.session, run, result.get("zones", []))

        # Update run with results
        run.status = "completed"
        run.metrics = result.get("metrics", {})
        run.runtime_seconds = (datetime.now(UTC) - start_time).total_seconds()
        run.updated_at = datetime.now(UTC)
        self.session.commit()

        logger.info(
            "simulation_completed",
            run_id=run_id,
            runtime_seconds=run.runtime_seconds,
        )

        return {"status": "completed", "run_id": run_id, "metrics": run.metrics}

    except CancellationError as e:
        # Handle cancellation separately
        logger.info("simulation_cancelled", run_id=run_id, message=str(e))

        # Update run status to cancelled
        run = self.session.get(Run, UUID(run_id))
        if run:
            run.status = "cancelled"
            run.error_message = f"Cancelled: {e}"
            run.runtime_seconds = (datetime.now(UTC) - start_time).total_seconds()
            run.updated_at = datetime.now(UTC)
            self.session.commit()

        # Store any partial artifacts for debugging
        output_dir = get_run_artifact_dir(run_id)
        if output_dir.exists() and run:
            store_artifacts(self.session, run, output_dir)

        return {"status": "cancelled", "run_id": run_id, "message": str(e)}

    except Exception as e:
        logger.error("simulation_failed", run_id=run_id, error=str(e), exc_info=True)

        # Update run status
        run = self.session.get(Run, UUID(run_id))
        if run:
            run.status = "failed"
            run.error_message = str(e)
            run.runtime_seconds = (datetime.now(UTC) - start_time).total_seconds()
            run.updated_at = datetime.now(UTC)
            self.session.commit()

        raise

    finally:
        # Restore original signal handler
        signal.signal(signal.SIGTERM, original_handler)


def store_artifacts(session: Any, run: Run, output_dir: Path) -> None:
    """Store simulation artifacts in database."""
    for file_path in output_dir.glob("**/*"):
        if not file_path.is_file():
            continue

        # Determine artifact kind based on file extension
        suffix = file_path.suffix.lower()
        if suffix == ".idf":
            kind = "idf"
        elif suffix == ".sql":
            kind = "sql"
        elif suffix in [".csv", ".tsv"]:
            kind = "csv"
        elif suffix in [".html", ".htm"]:
            kind = "html"
        elif suffix in [".log", ".err", ".out"]:
            kind = "log"
        else:
            kind = "other"

        # Compute SHA256
        sha256 = hashlib.sha256(file_path.read_bytes()).hexdigest()

        artifact = Artifact(
            run_id=run.id,
            kind=kind,
            path=file_path.relative_to(get_settings().artifacts_base_path).as_posix(),
            filename=file_path.name,
            sha256=sha256,
            size_bytes=file_path.stat().st_size,
        )
        session.add(artifact)

    session.commit()
    logger.info("artifacts_stored", run_id=str(run.id), count=len(list(output_dir.glob("**/*"))))


def store_zone_results(session: Any, run: Run, zones: list[dict[str, Any]]) -> None:
    """
    Store zone thermal performance results.

    Supports multiple RunPeriods - each zone record includes run_period_name field.
    """
    for zone_data in zones:
        zone_result = ZoneResult(
            run_id=run.id,
            run_period_name=zone_data.get("run_period_name", "Annual"),
            zone_type=zone_data.get("zone_type", "unknown"),
            zone_name=zone_data.get("zone_name", ""),
            design_peak_heat_w=zone_data.get("design_peak_heat_w", 0.0),
            design_peak_cool_w=zone_data.get("design_peak_cool_w", 0.0),
            coincident_peak_heat_w=zone_data.get("coincident_peak_heat_w", 0.0),
            coincident_peak_cool_w=zone_data.get("coincident_peak_cool_w", 0.0),
            eui_kwh_per_m2_per_year=zone_data.get("eui_kwh_per_m2_per_year", 0.0),
            demand_bins=zone_data.get("demand_bins", {}),
            monthly_eflh=zone_data.get("monthly_eflh", {}),
        )
        session.add(zone_result)

    session.commit()
    logger.info("zone_results_stored", run_id=str(run.id), count=len(zones))


def get_run_artifact_dir(run_id: UUID | str) -> Path:
    """Return filesystem path for a run's artifacts directory."""
    return get_settings().artifacts_base_path / "runs" / str(run_id)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10))
@app.task(name="worker.tasks.cleanup_old_runs")
def cleanup_old_runs() -> dict[str, int | dict[str, int]]:
    """Clean up stale and old runs.

    Phase 1 - Stale run detection (configurable via settings):
    - pending > 30 min → failed (worker never picked up)
    - running > 2 hours → failed (worker crashed)
    - cancelling > 10 min → cancelled (revoke failed)

    Phase 2 - Retention cleanup (configurable via settings):
    - completed: 30 days (default)
    - failed: 7 days (default) - keep artifacts for debugging
    - cancelled: 7 days (default) - keep artifacts for debugging
    """
    logger.info("cleanup_started")
    settings = get_settings()

    with SessionLocal() as session:
        now = datetime.now(UTC)
        total_deleted = 0

        # Phase 1: Handle stale runs (orphaned in intermediate states)
        stale_counts = {"pending": 0, "running": 0, "cancelling": 0}

        # Stale pending runs (worker never picked up task)
        stale_pending_cutoff = now - timedelta(minutes=settings.stale_pending_timeout_minutes)
        stale_pending = session.exec(
            select(Run).where(
                Run.status == "pending",
                Run.created_at < stale_pending_cutoff,
            )
        ).all()
        for run in stale_pending:
            run.status = "failed"
            run.error_message = "Timed out waiting for worker"
            run.updated_at = now
            stale_counts["pending"] += 1

        # Stale running runs (worker crashed)
        stale_running_cutoff = now - timedelta(minutes=settings.stale_running_timeout_minutes)
        stale_running = session.exec(
            select(Run).where(
                Run.status == "running",
                Run.updated_at < stale_running_cutoff,
            )
        ).all()
        for run in stale_running:
            run.status = "failed"
            run.error_message = "Worker terminated unexpectedly"
            run.updated_at = now
            stale_counts["running"] += 1

        # Stale cancelling runs (revoke failed, worker died)
        stale_cancelling_cutoff = now - timedelta(minutes=settings.stale_cancelling_timeout_minutes)
        stale_cancelling = session.exec(
            select(Run).where(
                Run.status == "cancelling",
                Run.updated_at < stale_cancelling_cutoff,
            )
        ).all()
        for run in stale_cancelling:
            run.status = "cancelled"
            run.error_message = "Cancelled - worker was terminated"
            run.updated_at = now
            stale_counts["cancelling"] += 1

        if any(stale_counts.values()):
            session.commit()
            logger.info("stale_runs_cleaned", **stale_counts)

        # Phase 2: Define retention periods per status
        retention_config = {
            "completed": settings.artifacts_retention_days_completed,
            "failed": settings.artifacts_retention_days_failed,
            "cancelled": settings.artifacts_retention_days_cancelled,
        }

        for status, retention_days in retention_config.items():
            cutoff_date = now - timedelta(days=retention_days)
            query = select(Run).where(
                Run.created_at < cutoff_date,
                Run.status == status,
            )

            runs_to_delete = session.exec(query).all()
            count = len(runs_to_delete)

            logger.info(
                "cleanup_processing_status",
                status=status,
                retention_days=retention_days,
                count=count,
            )

            for run in runs_to_delete:
                # Delete associated artifacts from disk
                artifacts_path = get_run_artifact_dir(run.id)
                if artifacts_path.exists():
                    try:
                        # Delete all files in the directory
                        for file in artifacts_path.rglob("*"):
                            if file.is_file():
                                file.unlink()
                            elif file.is_dir() and file != artifacts_path:
                                # Remove empty subdirectories
                                try:
                                    file.rmdir()
                                except OSError as e:
                                    logger.warning(
                                        "subdirectory_removal_failed",
                                        run_id=str(run.id),
                                        dir=str(file),
                                        error=str(e),
                                    )

                        # Remove the main directory
                        artifacts_path.rmdir()
                        logger.debug("artifacts_deleted", run_id=str(run.id))
                    except Exception as e:
                        logger.warning(
                            "artifact_deletion_failed",
                            run_id=str(run.id),
                            error=str(e),
                        )

                # Delete from database (cascades to zones/artifacts)
                session.delete(run)
                total_deleted += 1

        session.commit()

        logger.info("cleanup_completed", total_deleted=total_deleted, **stale_counts)

        return {"deleted": total_deleted, "stale_fixed": stale_counts}


@app.task(name="worker.tasks.list_templates")
def list_templates() -> list[str]:
    """List available IDF templates.

    Returns:
        List of template names
    """
    from simulator.templating import list_available_templates

    return list_available_templates()


@app.task(name="worker.tasks.get_template_metadata")
def get_template_metadata(template_name: str) -> dict[str, Any]:
    """Get metadata for a template including space types and default params.

    Args:
        template_name: Name of the template

    Returns:
        Dict with template_name, description, readme, space_types, and default_params
    """
    from simulator.templating import get_default_space_type_params, load_template_metadata

    metadata = load_template_metadata(template_name)
    default_params = get_default_space_type_params(template_name)

    return {
        "template_name": template_name,
        "description": metadata.get("description"),
        "readme": metadata.get("readme"),
        "space_types": metadata.get("space_types", []),
        "default_params": {k: v.model_dump() for k, v in default_params.items()},
    }


@app.task(name="worker.tasks.get_template_space_types")
def get_template_space_types(template_name: str) -> list[str]:
    """Get space types for a template.

    Args:
        template_name: Name of the template

    Returns:
        List of space type names
    """
    from simulator.templating import get_space_types

    return get_space_types(template_name)


@app.task(name="worker.tasks.get_space_type_defaults")
def get_space_type_defaults(template_name: str, space_type: str) -> dict[str, Any] | None:
    """Get default parameters for a specific space type.

    Args:
        template_name: Name of the template
        space_type: Name of the space type

    Returns:
        Default parameters dict, or None if space type not found
    """
    from simulator.templating import get_default_space_type_params

    default_params = get_default_space_type_params(template_name)

    if space_type not in default_params:
        return None

    return default_params[space_type].model_dump()


@app.task(name="worker.tasks.check_energyplus_version")
def check_energyplus_version() -> dict[str, Any]:
    """
    Check EnergyPlus availability by running 'energyplus --version'.

    Returns:
        Dictionary with availability status, version output, and any errors
    """
    logger.info("checking_energyplus_version")
    settings = get_settings()

    # Construct potential paths to energyplus executable
    install_dir = Path(settings.energyplus_install_dir).expanduser().resolve()
    executable_candidates = [
        install_dir / "energyplus",  # Common on macOS/Linux
        "energyplus",  # Fall back to PATH
    ]

    last_error: str | None = None
    for executable in executable_candidates:
        try:
            result = subprocess.run(  # noqa: S603
                [str(executable), "--version"],
                capture_output=True,
                timeout=5,
                check=False,
                text=True,
            )

            version_output = result.stdout.strip() or result.stderr.strip()

            logger.info(
                "energyplus_check_completed",
                available=result.returncode == 0,
                exit_code=result.returncode,
                executable=str(executable),
            )

            return {
                "available": result.returncode == 0,
                "version_output": version_output,
                "exit_code": result.returncode,
                "error": None if result.returncode == 0 else result.stderr.strip(),
                "executable": str(executable),
            }

        except FileNotFoundError:
            last_error = f"Executable not found: {executable}"
            logger.debug("executable_not_found", executable=str(executable))
            continue

        except subprocess.TimeoutExpired:
            last_error = f"Command timed out: {executable} --version"
            logger.warning("energyplus_check_timeout", executable=str(executable))
            return {
                "available": False,
                "version_output": None,
                "exit_code": None,
                "error": last_error,
                "executable": str(executable),
            }

        except Exception as e:
            last_error = f"Unexpected error: {e}"
            logger.error(
                "energyplus_check_error",
                executable=str(executable),
                error=str(e),
                exc_info=True,
            )
            continue

    # None of the candidates worked
    logger.warning("energyplus_not_available", last_error=last_error)
    return {
        "available": False,
        "version_output": None,
        "exit_code": None,
        "error": last_error or "EnergyPlus executable not found",
        "executable": None,
    }
