"""Simulation run endpoints."""

from typing import Any
from uuid import UUID

from celery.result import AsyncResult
from fastapi import APIRouter, HTTPException, status
from sqlmodel import col, select
from sqlmodel.sql.expression import SelectOfScalar

from app.auth import UserClaims, user_has_run_access
from app.deps import AppSettings, CeleryApp, CurrentUser, DBSession
from core.dto import CancelRunResponse, RunCreate, RunResponse
from core.logging import get_logger
from core.models import Run, WeatherFile, WeatherFileAccess

router = APIRouter()
logger = get_logger(__name__)


def _apply_run_scope(
    query: SelectOfScalar[Run],
    user: UserClaims | None,
    settings: AppSettings,
) -> SelectOfScalar[Run]:
    """Apply user/tenant scoping to a runs query."""
    if not settings.auth_enabled or user is None or user.is_admin():
        return query

    tenant_scope = user.tenant_scope
    if tenant_scope:
        return query.where(Run.tenant == tenant_scope)

    return query.where(Run.user == user.user_id)


def _ensure_run_access(run: Run, user: UserClaims | None, settings: AppSettings) -> None:
    """Raise if the current user cannot access the run."""
    if not user_has_run_access(user, run, settings=settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this run",
        )


@router.post("", response_model=RunResponse, status_code=status.HTTP_201_CREATED)
async def create_run(
    run_data: RunCreate,
    db: DBSession,
    celery: CeleryApp,
    user: CurrentUser,
    settings: AppSettings,
) -> Run:
    """Submit a new simulation run to the task queue."""
    owner = user.user_id if user else run_data.user
    tenant_scope = user.tenant_scope if user else run_data.tenant

    weather_id = run_data.params.weather_file_id
    weather = None
    try:
        weather_uuid = UUID(weather_id)
        weather = db.get(WeatherFile, weather_uuid)
    except ValueError:
        weather = db.exec(select(WeatherFile).where(WeatherFile.wmo_station == weather_id)).first()

    if not weather:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weather file not found")

    if settings.auth_enabled and user and not user.is_admin():
        tenant_scope = user.tenant_scope
        if tenant_scope is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to use selected weather file",
            )

        if weather.source != "seeded":
            access = db.exec(
                select(WeatherFileAccess).where(
                    WeatherFileAccess.weather_file_id == weather.id,
                    WeatherFileAccess.tenant == tenant_scope,
                )
            ).first()
            if access is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Not authorized to use selected weather file",
                )

    # Create run record
    run = Run(
        status="pending",
        user=owner,
        tenant=tenant_scope,
        params=run_data.params.model_dump(),
    )

    db.add(run)
    db.commit()
    db.refresh(run)

    logger.info("run_created", run_id=str(run.id), user=run.user)

    # Submit to Celery with run_id as task_id for easier progress tracking
    try:
        celery.send_task(
            "worker.tasks.simulate_energyplus",
            args=[str(run.id)],
            kwargs={"params": run.params},
            task_id=str(run.id),  # Use run ID as Celery task ID
        )
        logger.info("task_submitted", run_id=str(run.id), task_id=str(run.id))
    except Exception as e:
        logger.error("task_submission_failed", run_id=str(run.id), error=str(e))
        run.status = "failed"
        run.error_message = f"Failed to submit task: {e}"
        db.commit()

    return run


@router.get("/{run_id}", response_model=RunResponse)
async def get_run(run_id: UUID, db: DBSession, user: CurrentUser, settings: AppSettings) -> Run:
    """Get simulation run status and results."""
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    _ensure_run_access(run, user, settings)
    return run


@router.get("", response_model=list[RunResponse])
async def list_runs(
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
    skip: int = 0,
    limit: int = 100,
) -> list[Run]:
    """List all simulation runs with pagination."""
    query: SelectOfScalar[Run] = select(Run)
    query = _apply_run_scope(query, user, settings)
    query = query.offset(skip).limit(limit).order_by(col(Run.created_at).desc())

    runs = db.exec(query).all()
    return list(runs)


@router.get("/{run_id}/progress")
async def get_run_progress(
    run_id: UUID,
    celery: CeleryApp,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
) -> dict[str, Any]:
    """Get live progress of a running simulation.

    Since we set task_id = run_id when submitting the task,
    we can directly query Celery using the run_id.
    """
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")

    _ensure_run_access(run, user, settings)

    # Get the task result using run_id (which is also the task_id)
    task: AsyncResult[str] = AsyncResult(str(run_id), app=celery)

    if task.state == "STARTED":
        return {
            "state": task.state,
            "current": task.info.get("current", 0),
            "total": task.info.get("total", 100),
            "status": task.info.get("status", ""),
        }
    elif task.state == "SUCCESS":
        return {
            "state": "COMPLETED",
            "current": 100,
            "total": 100,
            "status": "Simulation complete",
        }
    elif task.state == "FAILURE":
        return {
            "state": "FAILED",
            "current": 0,
            "total": 100,
            "status": str(task.info) if task.info else "Task failed",
        }
    else:
        return {
            "state": task.state,
            "current": 0,
            "total": 100,
            "status": f"Task state: {task.state}",
        }


@router.post("/{run_id}/cancel", response_model=CancelRunResponse)
async def cancel_run(
    run_id: UUID,
    celery: CeleryApp,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
) -> CancelRunResponse:
    """Cancel a pending or running simulation.

    This endpoint sends a SIGTERM signal to the Celery worker, which will
    gracefully terminate the simulation at the next checkpoint.
    """
    # Get the run from database
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")

    # Verify access
    _ensure_run_access(run, user, settings)

    # Check if run is cancellable
    if run.status not in ["pending", "running"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel run with status '{run.status}'. Only pending/running runs can be cancelled.",
        )

    # Update status to 'cancelling' in database
    run.status = "cancelling"
    db.commit()

    logger.info(
        "run_cancellation_requested", run_id=str(run_id), user=user.user_id if user else None
    )

    # Revoke the Celery task with SIGTERM (terminate=True sends SIGTERM on most platforms)
    try:
        celery.control.revoke(str(run_id), terminate=True, signal="SIGTERM")
        message = "Cancellation requested. Task will terminate at next checkpoint."
        logger.info("celery_task_revoked", run_id=str(run_id))
    except Exception as e:
        logger.error("celery_revoke_failed", run_id=str(run_id), error=str(e))
        message = f"Cancellation requested but revoke failed: {e}"

    # Re-fetch the run to check for race condition
    db.refresh(run)
    if run.status not in ["pending", "running", "cancelling"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Run status changed to '{run.status}' during cancellation. Cannot cancel.",
        )

    return CancelRunResponse(
        run_id=run_id,
        status=run.status,
        message=message,
    )
