"""Shared authentication helpers and models."""

from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from jose import JWTError, jwt
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from core.config import Settings, get_settings
from core.models import Run


class InvalidTokenError(Exception):
    """Raised when a JWT token cannot be decoded or validated."""


class UserClaims(BaseModel):
    """Normalized JWT claims used throughout the platform."""

    sub: str = Field(description="Subject identifier for the user")
    email: str | None = Field(default=None, description="Email for the user")
    roles: list[str] = Field(default_factory=list, description="Role names granted to the user")
    tenant: str | None = Field(
        default=None,
        description="Tenant/organization identifier used for multi-tenancy scoping",
    )
    expires_at: datetime = Field(alias="exp", description="Expiration timestamp")
    issued_at: datetime | None = Field(alias="iat", default=None, description="Issued-at timestamp")

    model_config: ClassVar[ConfigDict] = ConfigDict(
        populate_by_name=True,
        extra="allow",
    )

    @field_validator("roles", mode="before")
    @classmethod
    def _coerce_roles(cls, value: Any) -> list[str]:
        """Ensure roles is always a list of lowercase strings."""
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        if isinstance(value, list | tuple | set):
            return [str(role).lower() for role in value]
        raise ValueError("Invalid roles payload")

    @property
    def user_id(self) -> str:
        """Return canonical user identifier."""
        return self.sub

    @property
    def tenant_scope(self) -> str | None:
        """Return effective tenant identifier (defaults to subject)."""
        return self.tenant or self.sub

    def has_role(self, role: str) -> bool:
        """Check if the user has a given role."""
        return role.lower() in self.roles

    def is_admin(self) -> bool:
        """Determine whether the user has administrative privileges."""
        return self.has_role("admin")


def create_access_token(
    data: dict[str, str | datetime],
    expires_delta: timedelta | None = None,
    settings: Settings | None = None,
) -> str:
    """Create JWT access token."""
    settings = settings or get_settings()
    to_encode: dict[str, str | datetime] = data.copy()

    if expires_delta:
        expire = datetime.now(UTC) + expires_delta
    else:
        expire = datetime.now(UTC) + timedelta(minutes=settings.jwt_expire_minutes)

    to_encode.update({"exp": expire})
    encoded: str = jwt.encode(to_encode, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return encoded


def verify_token(token: str, settings: Settings | None = None) -> UserClaims:
    """Verify and decode JWT token into normalized claims."""
    settings = settings or get_settings()
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except JWTError as exc:
        raise InvalidTokenError("Failed to decode JWT token") from exc

    try:
        return UserClaims.model_validate(payload)
    except ValidationError as exc:
        raise InvalidTokenError("JWT payload missing required fields") from exc


def user_has_run_access(
    user: UserClaims | None,
    run: Run,
    settings: Settings | None = None,
) -> bool:
    """Determine whether the user has access to a given run."""
    settings = settings or get_settings()

    if not settings.auth_enabled or user is None:
        return True

    if user.is_admin():
        return True

    tenant_scope = user.tenant_scope
    if tenant_scope and run.tenant and run.tenant == tenant_scope:
        return True

    return bool(run.user and run.user == user.user_id)
