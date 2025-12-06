"""Domain models for EnergyPlus simulation platform."""

from datetime import UTC, datetime
from typing import Any, ClassVar, Literal
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column
from sqlmodel import Field, Relationship, SQLModel

# Artifact kind literals
ArtifactKind = Literal["idf", "sql", "csv", "html", "log", "other"]


def utcnow() -> datetime:
    """Return current UTC time as timezone-aware datetime."""
    return datetime.now(UTC)


class Run(SQLModel, table=True):
    """Simulation run record with parameters, status, and results.

    Status values:
        - pending: Queued, waiting for worker
        - running: Simulation in progress
        - completed: Successfully completed
        - failed: Simulation failed with error
        - cancelling: Cancellation requested, worker terminating
        - cancelled: Successfully cancelled by user

    metrics structure (for multi-RunPeriod support):
        {
            "RunPeriod1": {"floor_area_m2": X, "total_site_energy_kwh_yr": Y, ...},
            "RunPeriod2": {...},
            ...
        }
        For single RunPeriod, keys are the RunPeriod name from IDF (typically "Annual")
    """

    __tablename__: ClassVar[str] = "runs"  # pyright: ignore[reportIncompatibleVariableOverride]
    __table_args__: ClassVar[dict[str, Any]] = {"extend_existing": True}

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    status: str = Field(default="pending", index=True)  # See docstring for valid values
    created_at: datetime = Field(default_factory=utcnow, index=True)
    updated_at: datetime = Field(default_factory=utcnow)
    user: str | None = Field(default=None, index=True)
    tenant: str | None = Field(default=None, index=True)
    params: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    metrics: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    error_message: str | None = Field(default=None)
    runtime_seconds: float | None = Field(default=None)
    artifacts: list["Artifact"] = Relationship(back_populates="run", cascade_delete=True)
    zone_results: list["ZoneResult"] = Relationship(back_populates="run", cascade_delete=True)


class ZoneResult(SQLModel, table=True):
    """Thermal performance metrics for a specific zone.

    Zone types:
        - core: Interior zones
        - perimeter: Perimeter zones
        - building: Whole-building aggregate (special record)

    Peak load types:
        - design_peak: Non-coincident peak from HVAC sizing (individual zone max)
        - coincident_peak: Concurrent peak from timeseries (sum of all zones at each timestep, then max)

    demand_bins structure:
        {
            "fahrenheit": {"32_to_41F": {"heating_kwh": X, "cooling_kwh": Y}, ...},  # 9°F bins
            "celsius": {"0_to_5C": {"heating_kwh": X, "cooling_kwh": Y}, ...}  # 5°C bins
        }

    monthly_eflh structure:
        {
            "january": {"heating_eflh": X, "cooling_eflh": Y},
            "february": {...},
            ...
        }
    """

    __tablename__: ClassVar[str] = "zone_results"  # pyright: ignore[reportIncompatibleVariableOverride]
    __table_args__: ClassVar[dict[str, Any]] = {"extend_existing": True}

    id: int | None = Field(default=None, primary_key=True)
    run_id: UUID = Field(foreign_key="runs.id", index=True)
    run_period_name: str = Field(default="Annual", index=True)
    zone_type: str = Field(index=True)  # core, perimeter, building
    zone_name: str = Field(default="")
    # Design peaks (non-coincident, from HVAC sizing calculations)
    design_peak_heat_w: float = Field(default=0.0)  # W - individual zone max
    design_peak_cool_w: float = Field(default=0.0)  # W - individual zone max
    # Coincident peaks (concurrent, from timeseries analysis)
    coincident_peak_heat_w: float = Field(default=0.0)  # W - concurrent building max
    coincident_peak_cool_w: float = Field(default=0.0)  # W - concurrent building max
    eui_kwh_per_m2_per_year: float = Field(default=0.0)  # kWh/m²/yr
    demand_bins: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    monthly_eflh: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    run: Run | None = Relationship(back_populates="zone_results")


class Artifact(SQLModel, table=True):
    """Stored simulation artifacts (IDF, outputs, SQL databases)."""

    __tablename__: ClassVar[str] = "artifacts"  # pyright: ignore[reportIncompatibleVariableOverride]
    __table_args__: ClassVar[dict[str, Any]] = {"extend_existing": True}

    id: int | None = Field(default=None, primary_key=True)
    run_id: UUID = Field(foreign_key="runs.id", index=True)
    kind: str = Field(index=True)  # Will be ArtifactKind values: idf, sql, csv, html, log, other
    path: str = Field(default="")
    filename: str = Field(default="")
    sha256: str = Field(default="")
    size_bytes: int = Field(default=0)
    created_at: datetime = Field(default_factory=utcnow)
    run: Run | None = Relationship(back_populates="artifacts")


class WeatherFile(SQLModel, table=True):
    """Weather file (EPW) for building simulations."""

    __tablename__: ClassVar[str] = "weather_files"  # pyright: ignore[reportIncompatibleVariableOverride]
    __table_args__: ClassVar[dict[str, Any]] = {"extend_existing": True}

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    location_name: str = Field(index=True)  # "Chicago O'Hare International Airport"
    city: str = Field(index=True)
    state: str | None = Field(default=None)
    country: str = Field(index=True)
    climate_zone: str = Field(index=True)  # "5A"
    latitude_deg: float = Field(default=0.0)
    longitude_deg: float = Field(default=0.0)
    elevation_m: float | None = Field(default=None)  # meters
    wmo_station: str | None = Field(default=None, index=True)  # WMO station ID
    tmy_type: str | None = Field(default=None, index=True)  # TMY3, TMYx, CWEC, IWEC, etc.
    tmy_years: str | None = Field(default=None, index=True)  # 2004-2018, 2007-2021, etc.
    source: str = Field(default="seeded")  # seeded, custom, uploaded
    file_path: str = Field(default="")
    sha256: str = Field(default="", index=True)
    file_size_bytes: int = Field(default=0)
    epw_metadata: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow, index=True)
    updated_at: datetime = Field(default_factory=utcnow)
    access_entries: list["WeatherFileAccess"] = Relationship(
        back_populates="weather_file", cascade_delete=True
    )


class WeatherFileAccess(SQLModel, table=True):
    """Association between tenants and weather files."""

    __tablename__: ClassVar[str] = "weather_file_access"  # pyright: ignore[reportIncompatibleVariableOverride]
    __table_args__: ClassVar[dict[str, Any]] = {"extend_existing": True}

    weather_file_id: UUID = Field(foreign_key="weather_files.id", primary_key=True)
    tenant: str = Field(primary_key=True)
    created_at: datetime = Field(default_factory=utcnow)
    weather_file: WeatherFile | None = Relationship(back_populates="access_entries")
