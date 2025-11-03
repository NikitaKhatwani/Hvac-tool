"""Celery tasks for EnergyPlus simulations."""

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from celery import Task
from sqlmodel import col, select
from tenacity import retry, stop_after_attempt, wait_exponential

from core.config import get_settings
from core.db import create_session_factory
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


@app.task(base=DBTask, bind=True, name="worker.tasks.simulate_energyplus")  # type: ignore[arg-type]
def simulate_energyplus(self: DBTask, run_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Execute EnergyPlus simulation and store results."""
    logger.info("simulation_started", run_id=run_id)
    start_time = datetime.now(UTC)

    try:
        # Get run from database
        run = self.session.get(Run, UUID(run_id))
        if not run:
            raise ValueError(f"Run {run_id} not found")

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
            """Update Celery task progress state."""
            self.update_state(
                state="STARTED",
                meta={
                    "current": int(percent),
                    "total": 100,
                    "status": message,
                },
            )
            logger.debug("progress_update", run_id=run_id, percent=percent, message=message)

        # Execute simulation with progress tracking
        logger.info("invoking_simulator", run_id=run_id, params=params)
        result = run_simulation(params, str(output_dir), progress_callback=progress_callback)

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
    """Store zone thermal performance results."""
    for zone_data in zones:
        zone_result = ZoneResult(
            run_id=run.id,
            zone_type=zone_data.get("zone_type", "unknown"),
            zone_name=zone_data.get("zone_name", ""),
            peak_heat_w=zone_data.get("peak_heat_w", 0.0),
            peak_cool_w=zone_data.get("peak_cool_w", 0.0),
            eui_kwh_per_m2_per_year=zone_data.get("eui_kwh_per_m2_per_year", 0.0),
            demand_bins=zone_data.get("demand_bins", {}),
        )
        session.add(zone_result)

    session.commit()
    logger.info("zone_results_stored", run_id=str(run.id), count=len(zones))


def get_run_artifact_dir(run_id: UUID | str) -> Path:
    """Return filesystem path for a run's artifacts directory."""
    return get_settings().artifacts_base_path / "runs" / str(run_id)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10))
@app.task(name="worker.tasks.cleanup_old_runs")
def cleanup_old_runs() -> dict[str, int]:
    """Clean up old completed/failed runs (periodic task)."""
    logger.info("cleanup_started")

    with SessionLocal() as session:
        # Delete runs older than 30 days
        cutoff_date = datetime.now(UTC) - timedelta(days=30)
        query = select(Run).where(
            Run.created_at < cutoff_date,
            col(Run.status).in_(["completed", "failed"]),
        )

        runs_to_delete = session.exec(query).all()
        count = len(runs_to_delete)

        for run in runs_to_delete:
            # Delete associated artifacts from disk
            artifacts_path = get_run_artifact_dir(run.id)
            if artifacts_path.exists():
                for file in artifacts_path.glob("**/*"):
                    if file.is_file():
                        file.unlink()
                artifacts_path.rmdir()

            # Delete from database (cascades to zones/artifacts)
            session.delete(run)

        session.commit()
        logger.info("cleanup_completed", deleted_count=count)

        return {"deleted": count}
