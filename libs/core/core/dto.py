"""Data transfer objects for API requests/responses."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class SpaceTypeParams(BaseModel):
    """Parameters for a specific space type (e.g., Office, Warehouse).

    Contains all thermal and operational parameters that can vary by space type.
    All fields are required - defaults should be defined in template metadata.
    """

    # Envelope thermal performance
    roof_u_value_w_per_m2_k: float = Field(gt=0, description="Roof U-value in W/m²·K")
    wall_u_value_w_per_m2_k: float = Field(gt=0, description="Wall U-value in W/m²·K")

    # Internal loads
    lighting_power_density_w_per_m2: float = Field(
        gt=0, description="Lighting power density in W/m²"
    )
    equipment_power_density_w_per_m2: float = Field(
        gt=0, description="Equipment power density in W/m²"
    )

    # Ventilation and infiltration
    infiltration_rate_m3_per_s_per_m2: float = Field(
        ge=0, description="Infiltration rate in m³/s per m² of exterior surface"
    )
    ventilation_rate_m3_per_s_per_m2: float = Field(
        ge=0, description="Ventilation rate in m³/s per m² of floor area"
    )

    # HVAC setpoints (Celsius)
    heating_setpoint_c: float = Field(description="Occupied heating setpoint in °C")
    heating_setback_delta_c: float = Field(
        description="Heating setback delta in °C (typically negative)"
    )
    cooling_setpoint_c: float = Field(description="Occupied cooling setpoint in °C")
    cooling_setback_delta_c: float = Field(
        description="Cooling setback delta in °C (typically positive)"
    )

    # HVAC equipment performance (RTU/Heat Pump) - optional with defaults
    cooling_cop: float = Field(
        default=3.5,
        gt=0,
        description="DX cooling coefficient of performance (W/W)",
    )
    heating_cop: float = Field(
        default=3.0,
        gt=0,
        description="Heat pump heating coefficient of performance (W/W)",
    )
    hp_min_oat_c: float = Field(
        default=-8.3,
        description="Minimum outdoor air temperature for heat pump operation (°C). "
        "Below this temperature, electric backup provides 100% of heating.",
    )


class SimulationParams(BaseModel):
    """Parameters for an EnergyPlus simulation run.

    All thermal parameters are specified per space type via `space_type_params`.
    Building geometry parameters are building-wide.
    """

    # Template selection (defaults to AMZL_v0 for backwards compatibility)
    template_name: str = Field(
        default="AMZL_v0",
        description="IDF template name (e.g., 'AMZL_v0', 'AMZL_v1_HP')",
    )

    # Weather (required)
    weather_file_id: str = Field(description="Weather file ID (UUID or WMO station code)")

    # Per-space-type parameters (required)
    space_type_params: dict[str, SpaceTypeParams] = Field(
        description="Parameters by space type (e.g., {'Office': {...}, 'Warehouse': {...}})",
    )

    # Building geometry (internal defaults for template compatibility)
    floor_area_m2: float = Field(gt=0, default=1000.0, description="Floor area in m²")
    aspect_ratio: float = Field(gt=0, default=1.5, description="Length/width ratio")
    orientation_deg: float = Field(
        ge=0, lt=360, default=0.0, description="Building orientation in degrees"
    )

    # Design day selections (optional - defaults used if not specified)
    # These control HVAC sizing calculations from the DDY file
    heating_design_days: list[str] | None = Field(
        default=None,
        description="Heating design day conditions to use for sizing (e.g., ['Ann Htg 99% Condns DB']). "
        "If not specified, defaults to 99% annual heating conditions.",
    )
    cooling_design_days: list[str] | None = Field(
        default=None,
        description="Cooling design day conditions to use for sizing (e.g., ['Ann Clg 1% Condns DB=>MWB']). "
        "If not specified, defaults to 1% annual cooling conditions.",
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


class TemplateMetadataResponse(BaseModel):
    """Response for template metadata including space types."""

    template_name: str = Field(description="Name of the IDF template")
    description: str | None = Field(default=None, description="Short description of the template")
    readme: str | None = Field(
        default=None,
        description="Markdown-formatted readme explaining template assumptions and details",
    )
    space_types: list[str] = Field(description="Available space types in this template")
    default_params: dict[str, SpaceTypeParams] = Field(
        description="Default parameters for each space type"
    )


# EoL Calculator Export DTOs
# These models format Quest simulation data for the HVAC End-of-Life Calculator spreadsheet


class CalculatorExportRow(BaseModel):
    """Single row for EoL Calculator zone splits tabs.

    Format matches HeatingZoneSplits, CoolingZoneSplits, etc. tabs in the calculator.
    Each row represents energy distribution for a building/zone type combination.

    Column order in calculator:
    building_name, SpaceType, Source, template_type, version, applicable_region,
    city, design_space_file, [temperature bins...]
    """

    building_name: str = Field(description="Building identifier (from run or user-provided)")
    space_type: str = Field(description="Space type (e.g., 'Office', 'Retail')")
    source: str = Field(description="Zone source: Core, Perim, Ventilation_Core, Ventilation_Perim")
    # Additional metadata columns required by calculator
    template_type: str = Field(default="", description="Template type (optional)")
    version: str = Field(default="", description="Version (optional)")
    applicable_region: str = Field(default="", description="Applicable region (optional)")
    city: str = Field(default="", description="City name (optional)")
    design_space_file: str = Field(default="", description="Design space file reference (optional)")
    # Temperature bin values (5°F increments from -15 to 115°F)
    # Keys are bin labels like "[-15, -10)", values are normalized percentages (sum to 1.0)
    bin_values: dict[str, float] = Field(
        description="Normalized energy percentages per temperature bin"
    )


class CalculatorRatios(BaseModel):
    """Ratios tab data for EoL Calculator.

    Contains area and cooling load distribution ratios.

    Column order in calculator:
    building_name, template_version_region, template_version_region_space,
    template_version_region_city_space, city, design_space_file, area_ratio, cooling_ratio
    """

    building_name: str
    template_version_region: str = Field(default="", description="Template version region key")
    template_version_region_space: str = Field(
        default="", description="Template version region space key"
    )
    template_version_region_city_space: str = Field(default="", description="Full template key")
    city: str = Field(default="", description="City name")
    design_space_file: str = Field(default="", description="Design space file reference")
    area_ratio: float = Field(description="Ratio of zone floor area to total building area")
    cooling_ratio: float = Field(description="Ratio of zone cooling load to total cooling load")


class CalculatorExport(BaseModel):
    """Complete export package for EoL Calculator spreadsheet.

    Contains data formatted for all calculator input tabs:
    - HeatingZoneSplits: Heating energy distribution by temperature bin
    - CoolingZoneSplits: Cooling energy distribution by temperature bin
    - PeakHeatingZoneSplits: Peak heating load distribution
    - PeakCoolingZoneSplits: Peak cooling load distribution
    - Ratios: Area and load distribution ratios
    """

    run_id: UUID
    building_name: str = Field(description="Building name for calculator reference")
    space_type: str = Field(default="Office", description="Default space type for all zones")
    heating_zone_splits: list[CalculatorExportRow] = Field(
        description="Heating energy distribution by zone source and temperature bin"
    )
    cooling_zone_splits: list[CalculatorExportRow] = Field(
        description="Cooling energy distribution by zone source and temperature bin"
    )
    peak_heating_zone_splits: list[CalculatorExportRow] = Field(
        description="Peak heating load distribution (placeholder, typically same as energy)"
    )
    peak_cooling_zone_splits: list[CalculatorExportRow] = Field(
        description="Peak cooling load distribution (placeholder, typically same as energy)"
    )
    ratios: list[CalculatorRatios] = Field(description="Area and cooling load ratios per zone type")
    # Export metadata
    ventilation_estimated: bool = Field(
        default=False, description="True if ventilation loads were estimated (not from E+ data)"
    )
    export_notes: list[str] = Field(
        default_factory=list, description="Notes or warnings about the export data"
    )


# Design Day DTOs
# These models format DDY file data for API responses


class DesignDayInfo(BaseModel):
    """Parsed design day information from a DDY file.

    Represents a single SizingPeriod:DesignDay from EnergyPlus format.
    """

    name: str = Field(
        description="Full design day name (e.g., 'Boston-Logan Intl AP Ann Htg 99% Condns DB')"
    )
    location: str = Field(description="Location extracted from the name")
    condition_type: str = Field(description="Design condition type (e.g., 'Ann Htg 99% Condns DB')")
    day_type: str = Field(description="Type category: 'heating', 'cooling', or 'other'")
    month: int = Field(ge=1, le=12, description="Month of design day (1-12)")
    day_of_month: int = Field(ge=1, le=31, description="Day of month")
    max_dry_bulb_c: float = Field(description="Maximum dry-bulb temperature in Celsius")
    humidity_condition: str = Field(
        description="Humidity condition type (e.g., 'Wetbulb', 'Dewpoint')"
    )
    wind_speed_m_s: float = Field(ge=0, description="Wind speed in m/s")
    wind_direction_deg: int = Field(
        ge=0, lt=360, description="Wind direction in degrees (N=0, S=180)"
    )
    short_name: str = Field(description="Shortened display name (same as condition_type)")


class DesignDayDefaults(BaseModel):
    """Default design day selections for HVAC sizing.

    These are the recommended design conditions for most applications.
    """

    heating: list[str] = Field(
        default=["Ann Htg 99% Condns DB"],
        description="Default heating design day condition types",
    )
    cooling: list[str] = Field(
        default=["Ann Clg 1% Condns DB=>MWB"],
        description="Default cooling design day condition types",
    )


class DesignDaysResponse(BaseModel):
    """Response containing available design days for a weather file.

    Parsed from the corresponding DDY file, grouped by heating/cooling.
    """

    heating: list[DesignDayInfo] = Field(
        default_factory=list,
        description="Available heating design days",
    )
    cooling: list[DesignDayInfo] = Field(
        default_factory=list,
        description="Available cooling design days",
    )
    defaults: DesignDayDefaults = Field(
        default_factory=DesignDayDefaults,
        description="Recommended default selections",
    )
