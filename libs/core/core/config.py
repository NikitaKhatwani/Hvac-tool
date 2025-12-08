"""Configuration management using pydantic-settings."""

import json
from urllib.parse import quote

from pydantic import DirectoryPath, Field, PostgresDsn, RedisDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Global configuration with sensible defaults for local development."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Database
    database_url: PostgresDsn = Field(
        default="postgresql://postgres:postgres@localhost:5432/energyplus",  # type: ignore[assignment]
        description="PostgreSQL connection URL",
    )

    # Redis
    redis_url: RedisDsn = Field(
        default="redis://localhost:6379/0",  # type: ignore[assignment]
        description="Redis connection URL",
    )

    # API
    api_host: str = Field(default="localhost", description="API host")
    api_port: int = Field(default=8000, description="API port")
    api_cors_origins: list[str] = Field(
        default=["http://localhost:8501"],
        description="CORS allowed origins",
    )
    api_prefix: str = ""

    # Auth (disabled by default)
    jwt_secret: str = Field(
        default="dev-secret-change-in-production",
        description="JWT signing secret",
    )
    jwt_algorithm: str = Field(default="HS256", description="JWT algorithm")
    jwt_expire_minutes: int = Field(default=60 * 24, description="JWT expiration in minutes")
    auth_enabled: bool = Field(default=True, description="Enable JWT authentication")

    # Celery
    celery_broker_url: str = Field(
        default="redis://localhost:6379/0",
        description="Celery broker URL",
    )
    celery_result_backend: str = Field(
        default="redis://localhost:6379/0",
        description="Celery result backend URL",
    )

    # EnergyPlus
    energyplus_install_dir: str = Field(
        default="/Applications/EnergyPlus-25-1-0",  # macOS typical default; override via ENERGYPLUS_INSTALL_DIR
        description="Root directory of EnergyPlus installation (must contain Python/pyenergyplus). Used to add bindings to sys.path.",
    )
    simulation_timeout_seconds: int = Field(
        default=600,
        description="Simulation timeout in seconds",
    )
    artifacts_base_path: DirectoryPath = Field(
        default=...,
        description="Base path for artifacts (weather files, simulations). Use absolute path for production/cloud deployments (e.g., /mnt/efs/artifacts)",
    )
    artifacts_retention_days_cancelled: int = Field(
        default=7,
        description="Days to retain artifacts from cancelled runs before cleanup",
    )
    artifacts_retention_days_failed: int = Field(
        default=7,
        description="Days to retain artifacts from failed runs before cleanup",
    )
    artifacts_retention_days_completed: int = Field(
        default=30,
        description="Days to retain artifacts from completed runs before cleanup",
    )

    # Stale run detection (for cleanup task)
    stale_pending_timeout_minutes: int = Field(
        default=30,
        description="Minutes before a 'pending' run is marked as failed (worker never picked up)",
    )
    stale_running_timeout_minutes: int = Field(
        default=120,
        description="Minutes before a 'running' run is marked as failed (worker crashed)",
    )
    stale_cancelling_timeout_minutes: int = Field(
        default=10,
        description="Minutes before a 'cancelling' run is marked as cancelled (revoke failed)",
    )

    # Observability
    log_level: str = Field(default="INFO", description="Logging level")
    otel_enabled: bool = Field(default=False, description="Enable OpenTelemetry")
    otel_endpoint: str = Field(
        default="http://localhost:4317",
        description="OTLP endpoint",
    )
    service_name: str = Field(default="energyplus-platform", description="Service name for tracing")

    # Feature Flags
    ui_simplified_mode: bool = Field(
        default=False,
        description="Enable simplified UI mode for client demos (hides advanced features)",
    )

    @field_validator("database_url", mode="before")
    @classmethod
    def _coerce_secret_json_to_dsn(cls, value: str | object) -> str | object:
        """
        RDS Secrets Manager entries are JSON blobs. When passed verbatim via env vars,
        convert them into a proper Postgres DSN so pydantic can validate them.
        """
        if not isinstance(value, str):
            return value
        trimmed = value.strip()
        if not trimmed.startswith("{") or not trimmed.endswith("}"):
            return value
        try:
            secret = json.loads(trimmed)
        except json.JSONDecodeError:
            return value

        username = secret.get("username")
        password = secret.get("password")
        host = secret.get("host")
        port = secret.get("port")
        dbname = secret.get("dbname") or "postgres"

        if not all([username, password, host, port]):
            return value

        # URL-encode credentials to safely embed special characters
        encoded_username = quote(str(username), safe="")
        encoded_password = quote(str(password), safe="")

        return f"postgresql://{encoded_username}:{encoded_password}@{host}:{port}/{dbname}"


# Singleton instance
_settings: Settings | None = None


def get_settings() -> Settings:
    """Get or create settings singleton."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
