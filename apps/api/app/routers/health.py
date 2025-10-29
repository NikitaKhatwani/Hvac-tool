"""Health check endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import text

from app.deps import DBSession, RedisClient
from core.dto import HealthResponse

router = APIRouter()


@router.get("/healthz", response_model=HealthResponse)
async def health_check(db: DBSession, redis: RedisClient) -> HealthResponse:
    """Health check endpoint with database and Redis status."""
    # Check database
    db_status = "unknown"
    try:
        db.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception:
        db_status = "disconnected"

    # Check Redis
    redis_status = "unknown"
    try:
        redis.ping()
        redis_status = "connected"
    except Exception:
        redis_status = "disconnected"

    overall_status = (
        "healthy" if db_status == "connected" and redis_status == "connected" else "degraded"
    )

    return HealthResponse(
        status=overall_status,
        db=db_status,
        redis=redis_status,
        timestamp=datetime.now(UTC),
    )
