"""Simulation run endpoints."""

from uuid import UUID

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

    # Submit to Celery (task name matches worker definition)
    try:
        celery.send_task(
            "worker.tasks.simulate_energyplus",
            args=[str(run.id)],
            kwargs={"params": run.params},
        )
        logger.info("task_submitted", run_id=str(run.id))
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
