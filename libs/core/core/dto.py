"""Data transfer objects for API requests/responses."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class SimulationParams(BaseModel):
    """Parameters for an EnergyPlus simulation run.

    Focused on client-specified thermal and operational performance parameters.
    Building geometry parameters have defaults to maintain template compatibility.
    """

    # Weather (required)
    weather_file_id: str = Field(description="Weather file ID (UUID or WMO station code)")

    # Envelope thermal performance
    roof_u_value_w_per_m2_k: float = Field(gt=0, default=0.3, description="Roof U-value in W/m²·K")
    wall_u_value_w_per_m2_k: float = Field(gt=0, default=0.5, description="Wall U-value in W/m²·K")

    # Internal loads
    lighting_power_density_w_per_m2: float = Field(
        gt=0, default=10.0, description="Lighting power density in W/m²"
    )
    equipment_power_density_w_per_m2: float = Field(
        gt=0, default=10.0, description="Equipment power density in W/m²"
    )

    # Ventilation and infiltration
    infiltration_rate_m3_per_s_per_m2: float = Field(
        ge=0, default=0.0003, description="Infiltration rate in m³/s per m² of exterior surface"
    )
    ventilation_rate_m3_per_s_per_m2: float = Field(
        ge=0, default=0.003, description="Ventilation rate in m³/s per m² of floor area"
    )

    # HVAC setpoints (Celsius)
    heating_setpoint_c: float = Field(default=21.0, description="Occupied heating setpoint in °C")
    heating_setback_delta_c: float = Field(
        default=-5.0, description="Heating setback delta in °C (typically negative)"
    )
    cooling_setpoint_c: float = Field(default=24.0, description="Occupied cooling setpoint in °C")
    cooling_setback_delta_c: float = Field(
        default=3.0, description="Cooling setback delta in °C (typically positive)"
    )

    # Building geometry (internal defaults for template compatibility)
    floor_area_m2: float = Field(gt=0, default=1000.0, description="Floor area in m²")
    aspect_ratio: float = Field(gt=0, default=1.5, description="Length/width ratio")
    orientation_deg: float = Field(
        ge=0, lt=360, default=0.0, description="Building orientation in degrees"
    )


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

    Peak load types:
        - design_peak: Non-coincident peak from HVAC sizing (for equipment selection)
        - coincident_peak: Concurrent peak from timeseries (actual peak demand)
    """

    run_id: UUID
    run_period_name: str
    zone_type: str
    zone_name: str
    design_peak_heat_w: float
    design_peak_cool_w: float
    coincident_peak_heat_w: float
    coincident_peak_cool_w: float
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
