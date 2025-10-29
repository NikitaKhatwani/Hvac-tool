"""Zone results endpoints."""

from uuid import UUID

from fastapi import APIRouter
from sqlmodel import select

from app.deps import DBSession
from core.dto import ZoneResultResponse
from core.models import ZoneResult

router = APIRouter()


@router.get("", response_model=list[ZoneResultResponse])
async def list_zone_results(
    db: DBSession,
    run_id: UUID | None = None,
    zone_type: str | None = None,
    skip: int = 0,
    limit: int = 100,
) -> list[ZoneResult]:
    """Query zone thermal performance results with filters."""
    query = select(ZoneResult)

    if run_id:
        query = query.where(ZoneResult.run_id == run_id)
    if zone_type:
        query = query.where(ZoneResult.zone_type == zone_type)

    query = query.offset(skip).limit(limit)

    results = db.exec(query).all()
    return list(results)


@router.get("/{result_id}", response_model=ZoneResultResponse)
async def get_zone_result(result_id: int, db: DBSession) -> ZoneResult | None:
    """Get specific zone result by ID."""
    return db.get(ZoneResult, result_id)
