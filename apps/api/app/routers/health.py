"""Health check endpoints."""

from contextlib import suppress
from datetime import UTC, datetime

from celery.exceptions import TimeoutError as CeleryTimeoutError
from fastapi import APIRouter
from sqlmodel import text

from app.deps import CeleryApp, DBSession, RedisClient
from core.dto import HealthResponse

router = APIRouter()


# Worker health check cache TTL (in seconds)
# Caches result in Redis to prevent queue pollution from frequent health checks
_WORKER_HEALTH_CACHE_TTL = 60
_WORKER_HEALTH_CACHE_KEY = "health:worker:status"


@router.get("/healthz", response_model=HealthResponse)
async def health_check(db: DBSession, redis: RedisClient, celery: CeleryApp) -> HealthResponse:
    """Health check endpoint with database, Redis, and worker status."""
    # Check database
    db_status = "unknown"
    try:
        db.execute(text("SELECT 1"))  # pyright: ignore[reportDeprecated]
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

    # Check worker and EnergyPlus (with Redis caching to prevent queue pollution)
    # Try to get cached result from Redis
    worker_status = None
    with suppress(Exception):
        cached_status = redis.get(_WORKER_HEALTH_CACHE_KEY)
        if cached_status:
            worker_status = cached_status

    # If no cached result, check worker and cache the result
    if worker_status is None:
        try:
            task = celery.send_task("worker.tasks.check_energyplus_version")
            result = task.get(timeout=5)
            # Return the version output if available
            worker_status = result.get("version_output") or result.get("error")
        except (CeleryTimeoutError, ConnectionError, Exception):
            # If worker check fails, we mark it as unavailable but don't fail the whole health check
            worker_status = "unavailable"

        # Cache the result in Redis with TTL
        with suppress(Exception):
            redis.setex(
                _WORKER_HEALTH_CACHE_KEY, _WORKER_HEALTH_CACHE_TTL, worker_status or "unavailable"
            )

    overall_status = (
        "healthy" if db_status == "connected" and redis_status == "connected" else "degraded"
    )

    return HealthResponse(
        status=overall_status,
        db=db_status,
        redis=redis_status,
        worker=worker_status,
        timestamp=datetime.now(UTC),
    )
