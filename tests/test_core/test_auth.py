"""Tests for core authentication helpers."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

import core.config as core_config
from core.auth import UserClaims, user_has_run_access
from core.config import Settings
from core.models import Run


@pytest.fixture(autouse=True)
def reset_settings():
    """Reset global settings after each test."""
    previous = core_config._settings
    yield
    core_config._settings = previous


def make_claims(
    *,
    sub: str = "user@example.com",
    roles: list[str] | None = None,
    tenant: str | None = None,
) -> UserClaims:
    """Create UserClaims with a valid expiration for testing."""
    payload = {
        "sub": sub,
        "roles": roles or [],
        "tenant": tenant,
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    return UserClaims.model_validate(payload)


def test_user_has_run_access_for_admin():
    core_config._settings = Settings(auth_enabled=True)  # type: ignore[attr-defined]
    run = Run(id=uuid4(), tenant="tenant-a", user="user-a")
    claims = make_claims(roles=["admin"], tenant="other")

    assert user_has_run_access(claims, run) is True


def test_user_has_run_access_for_matching_tenant():
    core_config._settings = Settings(auth_enabled=True)  # type: ignore[attr-defined]
    run = Run(id=uuid4(), tenant="tenant-a", user="user-a")
    claims = make_claims(tenant="tenant-a")

    assert user_has_run_access(claims, run) is True


def test_user_denied_for_mismatched_tenant():
    core_config._settings = Settings(auth_enabled=True)  # type: ignore[attr-defined]
    run = Run(id=uuid4(), tenant="tenant-a", user="user-a")
    claims = make_claims(tenant="tenant-b")

    assert user_has_run_access(claims, run) is False


def test_access_allowed_when_auth_disabled():
    core_config._settings = Settings(auth_enabled=False)  # type: ignore[attr-defined]
    run = Run(id=uuid4(), tenant="tenant-a", user="user-a")
    claims = make_claims(tenant="tenant-b")

    assert user_has_run_access(claims, run) is True
