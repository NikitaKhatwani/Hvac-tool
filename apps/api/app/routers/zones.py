"""Zone results endpoints."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlmodel import col, select

from app.auth import user_has_run_access
from app.deps import AppSettings, CurrentUser, DBSession
from core.dto import ZoneResultResponse
from core.models import Run, ZoneResult

router = APIRouter()


@router.get("", response_model=list[ZoneResultResponse])
async def list_zone_results(
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
    run_id: UUID | None = None,
    run_period: str | None = None,
    zone_type: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[ZoneResult]:
    """
    Query zone thermal performance results with filters.

    Args:
        run_id: Filter by specific run ID
        run_period: Filter by RunPeriod name (e.g., "Annual", "Winter")
        zone_type: Filter by zone type (core, perimeter, building)
        skip: Pagination offset
        limit: Maximum results to return
    """
    query = select(ZoneResult)

    if run_id:
        run = db.get(Run, run_id)
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
        if not user_has_run_access(user, run, settings=settings):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")
        query = query.where(ZoneResult.run_id == run_id)
    if run_period:
        query = query.where(ZoneResult.run_period_name == run_period)
    if zone_type:
        query = query.where(ZoneResult.zone_type == zone_type)

    if settings.auth_enabled and user and not user.is_admin():
        tenant_scope = user.tenant_scope
        query = query.join(Run, col(Run.id) == col(ZoneResult.run_id))
        if tenant_scope:
            query = query.where(Run.tenant == tenant_scope)
        else:
            query = query.where(Run.user == user.user_id)

    query = query.offset(skip).limit(limit)

    results = db.exec(query).all()
    return list(results)


@router.get("/{result_id}", response_model=ZoneResultResponse)
async def get_zone_result(
    result_id: int,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
) -> ZoneResult | None:
    """Get specific zone result by ID."""
    zone_result = db.get(ZoneResult, result_id)
    if not zone_result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone result not found")

    run = db.get(Run, zone_result.run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found for zone result",
        )

    if not user_has_run_access(user, run, settings=settings):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized")

    return zone_result
