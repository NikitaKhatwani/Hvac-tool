"""Simulation run endpoints."""

from typing import Any
from uuid import UUID

from celery.result import AsyncResult
from fastapi import APIRouter, HTTPException, status
from sqlmodel import col, select

from app.deps import CeleryApp, CurrentUser, DBSession
from core.dto import RunCreate, RunResponse
from core.logging import get_logger
from core.models import Run

router = APIRouter()
logger = get_logger(__name__)


@router.post("", response_model=RunResponse, status_code=status.HTTP_201_CREATED)
async def create_run(
    run_data: RunCreate,
    db: DBSession,
    celery: CeleryApp,
    user: CurrentUser,
) -> Run:
    """Submit a new simulation run to the task queue."""
    # Create run record
    run = Run(
        status="pending",
        user=user or run_data.user,
        params=run_data.params.model_dump(),
        artifacts_path=f"./artifacts/{str(run_data.params)}",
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
async def get_run(run_id: UUID, db: DBSession) -> Run:
    """Get simulation run status and results."""
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    return run


@router.get("", response_model=list[RunResponse])
async def list_runs(
    db: DBSession,
    user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
) -> list[Run]:
    """List all simulation runs with pagination."""
    query = select(Run)
    if user:
        query = query.where(Run.user == user)
    query = query.offset(skip).limit(limit).order_by(col(Run.created_at).desc())

    runs = db.exec(query).all()
    return list(runs)


@router.get("/{run_id}/progress")
async def get_run_progress(run_id: UUID, celery: CeleryApp) -> dict[str, Any]:
    """Get live progress of a running simulation.

    Since we set task_id = run_id when submitting the task,
    we can directly query Celery using the run_id.
    """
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
