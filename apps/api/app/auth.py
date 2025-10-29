"""JWT authentication (stub implementation)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from jose import JWTError, jwt

from core.config import get_settings


def create_access_token(
    data: dict[str, str | datetime], expires_delta: timedelta | None = None
) -> str:
    """Create JWT access token."""
    settings = get_settings()
    to_encode: dict[str, str | datetime] = data.copy()

    if expires_delta:
        expire = datetime.now(UTC) + expires_delta
    else:
        expire = datetime.now(UTC) + timedelta(minutes=settings.jwt_expire_minutes)

    to_encode.update({"exp": expire})
    encoded: str = jwt.encode(to_encode, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return encoded


def verify_token(token: str) -> dict[str, str | datetime] | None:
    """Verify and decode JWT token."""
    settings = get_settings()
    try:
        payload: dict[str, Any] = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
        # Cast to expected type - JWT payload can contain strings or datetime objects
        result: dict[str, str | datetime] = payload
        return result
    except JWTError:
        return None
