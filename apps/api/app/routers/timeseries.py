"""Timeseries data endpoints for simulation results."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlmodel import and_, select

from app.auth import user_has_run_access
from app.deps import AppSettings, CurrentUser, DBSession
from core.config import get_settings
from core.logging import get_logger
from core.models import Artifact, Run

router = APIRouter()
logger = get_logger(__name__)


@router.get("/{run_id}")
async def get_timeseries(
    run_id: UUID,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
    run_period_name: str | None = None,
) -> dict[str, Any]:
    """
    Get timeseries data for a simulation run.

    Returns hourly energy consumption, zone temperatures, and heating/cooling loads.

    Args:
        run_id: UUID of the simulation run
        run_period_name: Optional RunPeriod name to filter by (defaults to first available)
    """
    # Verify run exists and is completed
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")

    if not user_has_run_access(user, run, settings=settings):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    if run.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Run status is '{run.status}', timeseries only available for completed runs",
        )

    # Find SQL artifact for this run
    query = select(Artifact).where(and_(Artifact.run_id == run_id, Artifact.kind == "sql"))
    artifact = db.exec(query).first()

    if not artifact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="SQL artifact not found for this run",
        )

    sql_path = get_settings().artifacts_base_path / artifact.path
    if not sql_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SQL file not found on disk: {sql_path}",
        )

    # Parse timeseries data
    try:
        from core.sql_parsing import parse_timeseries_from_sql

        timeseries_data = parse_timeseries_from_sql(sql_path, run_period_name=run_period_name)

        if not timeseries_data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to parse timeseries data from SQL file",
            )

        logger.info(
            "timeseries_retrieved",
            run_id=str(run_id),
            run_period_name=run_period_name or "first_available",
            data_points=len(timeseries_data.get("energy_consumption", [])),
        )

        return timeseries_data

    except Exception as e:
        logger.error("timeseries_retrieval_failed", run_id=str(run_id), error=str(e), exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error retrieving timeseries data: {e}",
        ) from e


@router.get("/{run_id}/peak-load-components")
async def get_peak_load_components(
    run_id: UUID,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
) -> dict[str, Any]:
    """
    Get peak cooling and heating load component breakdowns for a simulation run.

    Returns component-level breakdowns showing what drives peak loads:
    - Internal gains (lights, equipment, people)
    - Envelope gains/losses (walls, roof, windows)
    - Infiltration and interzone transfer
    - Time of peak occurrence

    Data is available for individual zones and the whole facility.
    """
    # Verify run exists and is completed
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")

    if not user_has_run_access(user, run, settings=settings):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    if run.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Run status is '{run.status}', peak load components only available for completed runs",
        )

    # Find SQL artifact for this run
    query = select(Artifact).where(and_(Artifact.run_id == run_id, Artifact.kind == "sql"))
    artifact = db.exec(query).first()

    if not artifact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="SQL artifact not found for this run",
        )

    sql_path = get_settings().artifacts_base_path / artifact.path
    if not sql_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SQL file not found on disk: {sql_path}",
        )

    # Parse peak load components
    try:
        from core.sql_parsing import parse_peak_load_components

        peak_data = parse_peak_load_components(sql_path)

        if not peak_data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to parse peak load components from SQL file",
            )

        # Convert dataclass results to dicts for JSON serialization
        result: dict[str, Any] = {}
        for load_type, components in peak_data.items():
            result[load_type] = {
                "load_type": components.load_type,
                "zones": [
                    {
                        "zone_name": z.zone_name,
                        "time_of_peak": z.time_of_peak,
                        "total_load_w": z.total_load_w,
                        "components": [
                            {
                                "name": c.name,
                                "value_w": c.value_w,
                                "category": c.category,
                            }
                            for c in z.components
                        ],
                    }
                    for z in components.zones
                ],
            }

        logger.info(
            "peak_load_components_retrieved",
            run_id=str(run_id),
            cooling_zones=len(result.get("cooling", {}).get("zones", [])),
            heating_zones=len(result.get("heating", {}).get("zones", [])),
        )

        return result

    except Exception as e:
        logger.error(
            "peak_load_components_retrieval_failed", run_id=str(run_id), error=str(e), exc_info=True
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error retrieving peak load components: {e}",
        ) from e
