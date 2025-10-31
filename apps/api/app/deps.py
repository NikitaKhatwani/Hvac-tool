"""FastAPI dependencies for dependency injection."""

from collections.abc import Generator
from typing import Annotated, Any, Protocol

from celery import Celery
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis import Redis
from sqlmodel import Session

from app.auth import InvalidTokenError, UserClaims, verify_token
from core.config import Settings, get_settings
from core.db import get_session

# Security scheme (optional JWT bearer)
security = HTTPBearer(auto_error=False)


class SupportsRedis(Protocol):  # minimal protocol for our usage
    def ping(self) -> Any: ...  # noqa: D401
    def close(self) -> None: ...


def get_redis() -> Generator[SupportsRedis, None, None]:
    """Get Redis client implementing SupportsRedis."""
    settings = get_settings()
    client = Redis.from_url(str(settings.redis_url), decode_responses=True)
    try:
        yield client
    finally:
        client.close()  # type: ignore[no-untyped-call]


def get_celery_app() -> Celery:
    """Get Celery app instance for task submission."""
    settings = get_settings()
    return Celery(
        "worker",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
    )


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> UserClaims | None:
    """Decode and validate JWT token to obtain user claims."""
    if not settings.auth_enabled:
        return None

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    try:
        return verify_token(credentials.credentials, settings=settings)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
        ) from exc


# Type aliases for dependency injection
DBSession = Annotated[Session, Depends(get_session)]
RedisClient = Annotated[SupportsRedis, Depends(get_redis)]
CeleryApp = Annotated[Celery, Depends(get_celery_app)]
CurrentUser = Annotated[UserClaims | None, Depends(get_current_user)]
AppSettings = Annotated[Settings, Depends(get_settings)]
