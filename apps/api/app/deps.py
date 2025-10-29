"""FastAPI dependencies for dependency injection."""

from collections.abc import Generator
from typing import Annotated

from celery import Celery
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer
from redis import Redis
from sqlmodel import Session

from core.config import Settings, get_settings
from core.db import get_session

# Security scheme (optional JWT bearer)
security = HTTPBearer(auto_error=False)


def get_redis() -> Generator[Redis, None, None]:
    """Get Redis client."""
    settings = get_settings()
    client = Redis.from_url(str(settings.redis_url), decode_responses=True)
    try:
        yield client
    finally:
        client.close()


def get_celery_app() -> Celery:
    """Get Celery app instance for task submission."""
    settings = get_settings()
    return Celery(
        "worker",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
    )


async def get_current_user(
    token: Annotated[str | None, Depends(security)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> str | None:
    """Get current user from JWT token (stub implementation)."""
    if not settings.auth_enabled:
        return None

    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    # TODO: Implement actual JWT validation
    # For now, just return a placeholder
    return "user@example.com"


# Type aliases for dependency injection
DBSession = Annotated[Session, Depends(get_session)]
RedisClient = Annotated[Redis, Depends(get_redis)]
CeleryApp = Annotated[Celery, Depends(get_celery_app)]
CurrentUser = Annotated[str | None, Depends(get_current_user)]
AppSettings = Annotated[Settings, Depends(get_settings)]
