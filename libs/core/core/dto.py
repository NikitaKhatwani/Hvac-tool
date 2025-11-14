"""Data transfer objects for API requests/responses."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class SimulationParams(BaseModel):
    """Parameters for an EnergyPlus simulation run."""

    # Building geometry
    floor_area_m2: float = Field(gt=0, description="Floor area in m²")
    window_to_wall_ratio: float = Field(ge=0, le=1, description="Window-to-wall ratio (0-1)")
    aspect_ratio: float = Field(gt=0, description="Length/width ratio")
    orientation_deg: float = Field(ge=0, lt=360, description="Building orientation in degrees")

    # Envelope
    wall_u_value_w_per_m2_k: float = Field(gt=0, description="Wall U-value in W/m²K")
    roof_u_value_w_per_m2_k: float = Field(gt=0, description="Roof U-value in W/m²K")
    window_u_value_w_per_m2_k: float = Field(gt=0, description="Window U-value in W/m²K")
    window_shgc: float = Field(ge=0, le=1, description="Solar heat gain coefficient")

    # Systems
    hvac_cop: float = Field(gt=0, description="HVAC coefficient of performance")
    ventilation_rate_m3_per_s_per_person: float = Field(
        ge=0, description="Ventilation rate in m³/s/person"
    )

    # Weather
    weather_file_id: str = Field(description="Weather file ID (UUID or WMO station code)")

    # Additional metadata
    climate_zone: str = Field(default="5A", description="ASHRAE climate zone")
    building_type: str = Field(default="office", description="Building type")


class RunCreate(BaseModel):
    """Request to create a new simulation run."""

    params: SimulationParams
    user: str | None = None
    tenant: str | None = None


class RunResponse(BaseModel):
    """Response for a simulation run."""

    id: UUID
    status: str
    created_at: datetime
    updated_at: datetime
    user: str | None
    tenant: str | None
    params: dict[str, Any]
    metrics: dict[str, Any] | None
    error_message: str | None
    runtime_seconds: float | None


class ZoneResultResponse(BaseModel):
    """Response for zone thermal performance.

    Includes monthly EFLH and temperature-binned energy data.
    Supports multiple RunPeriods via run_period_name field.
    """

    run_id: UUID
    run_period_name: str
    zone_type: str
    zone_name: str
    peak_heat_w: float
    peak_cool_w: float
    eui_kwh_per_m2_per_year: float
    demand_bins: dict[str, Any]
    monthly_eflh: dict[str, Any]


class ArtifactResponse(BaseModel):
    """Response for simulation artifact."""

    id: int
    run_id: UUID
    kind: str
    filename: str
    size_bytes: int
    sha256: str
    created_at: datetime


class CancelRunResponse(BaseModel):
    """Response for cancelling a simulation run."""

    run_id: UUID
    status: str
    message: str


class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    db: str | None = None
    redis: str | None = None
    worker: str | None = None
    timestamp: datetime
