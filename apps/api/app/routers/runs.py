"""Simulation run endpoints."""

from typing import Any
from uuid import UUID

from celery.result import AsyncResult
from fastapi import APIRouter, HTTPException, status
from sqlmodel import col, select
from sqlmodel.sql.expression import SelectOfScalar

from app.auth import UserClaims, user_has_run_access
from app.deps import AppSettings, CeleryApp, CurrentUser, DBSession
from core.dto import (
    CalculatorExport,
    CalculatorExportRow,
    CalculatorRatios,
    CancelRunResponse,
    RunCreate,
    RunResponse,
    SimulationParams,
)
from core.logging import get_logger
from core.models import Run, WeatherFile, WeatherFileAccess, ZoneResult

router = APIRouter()
logger = get_logger(__name__)


def _apply_run_scope(
    query: SelectOfScalar[Run],
    user: UserClaims | None,
    settings: AppSettings,
) -> SelectOfScalar[Run]:
    """Apply user/tenant scoping to a runs query."""
    if not settings.auth_enabled or user is None or user.is_admin():
        return query

    tenant_scope = user.tenant_scope
    if tenant_scope:
        return query.where(Run.tenant == tenant_scope)

    return query.where(Run.user == user.user_id)


def _ensure_run_access(run: Run, user: UserClaims | None, settings: AppSettings) -> None:
    """Raise if the current user cannot access the run."""
    if not user_has_run_access(user, run, settings=settings):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this run",
        )


@router.post("", response_model=RunResponse, status_code=status.HTTP_201_CREATED)
async def create_run(
    run_data: RunCreate,
    db: DBSession,
    celery: CeleryApp,
    user: CurrentUser,
    settings: AppSettings,
) -> Run:
    """Submit a new simulation run to the task queue."""
    owner = user.user_id if user else run_data.user
    tenant_scope = user.tenant_scope if user else run_data.tenant

    weather_id = run_data.params.weather_file_id
    weather = None
    try:
        weather_uuid = UUID(weather_id)
        weather = db.get(WeatherFile, weather_uuid)
    except ValueError:
        weather = db.exec(select(WeatherFile).where(WeatherFile.wmo_station == weather_id)).first()

    if not weather:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Weather file not found")

    if settings.auth_enabled and user and not user.is_admin():
        tenant_scope = user.tenant_scope
        if tenant_scope is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to use selected weather file",
            )

        if weather.source != "seeded":
            access = db.exec(
                select(WeatherFileAccess).where(
                    WeatherFileAccess.weather_file_id == weather.id,
                    WeatherFileAccess.tenant == tenant_scope,
                )
            ).first()
            if access is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Not authorized to use selected weather file",
                )

    # Create run record
    run = Run(
        status="pending",
        user=owner,
        tenant=tenant_scope,
        params=run_data.params.model_dump(),
    )

    db.add(run)
    db.commit()
    db.refresh(run)

    logger.info("run_created", run_id=str(run.id), user=run.user)

    # Submit to Celery with run_id as task_id for easier progress tracking
    try:
        celery.send_task(
            "worker.tasks.simulate_energyplus",
            args=[str(run.id)],
            kwargs={"params": run.params},
            task_id=str(run.id),  # Use run ID as Celery task ID
        )
        logger.info("task_submitted", run_id=str(run.id), task_id=str(run.id))
    except Exception as e:
        logger.error("task_submission_failed", run_id=str(run.id), error=str(e))
        run.status = "failed"
        run.error_message = f"Failed to submit task: {e}"
        db.commit()

    return run


@router.get("/{run_id}", response_model=RunResponse)
async def get_run(run_id: UUID, db: DBSession, user: CurrentUser, settings: AppSettings) -> Run:
    """Get simulation run status and results."""
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    _ensure_run_access(run, user, settings)
    return run


@router.get("", response_model=list[RunResponse])
async def list_runs(
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
    skip: int = 0,
    limit: int = 100,
) -> list[Run]:
    """List all simulation runs with pagination."""
    query: SelectOfScalar[Run] = select(Run)
    query = _apply_run_scope(query, user, settings)
    query = query.offset(skip).limit(limit).order_by(col(Run.created_at).desc())

    runs = db.exec(query).all()
    return list(runs)


@router.get("/{run_id}/progress")
async def get_run_progress(
    run_id: UUID,
    celery: CeleryApp,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
) -> dict[str, Any]:
    """Get live progress of a running simulation.

    Since we set task_id = run_id when submitting the task,
    we can directly query Celery using the run_id.
    """
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")

    _ensure_run_access(run, user, settings)

    # Get the task result using run_id (which is also the task_id)
    task: AsyncResult[str] = AsyncResult(str(run_id), app=celery)

    if task.state == "STARTED":
        return {
            "state": task.state,
            "current": task.info.get("current", 0),
            "total": task.info.get("total", 100),
            "status": task.info.get("status", ""),
        }
    elif task.state == "SUCCESS":
        return {
            "state": "COMPLETED",
            "current": 100,
            "total": 100,
            "status": "Simulation complete",
        }
    elif task.state == "FAILURE":
        return {
            "state": "FAILED",
            "current": 0,
            "total": 100,
            "status": str(task.info) if task.info else "Task failed",
        }
    else:
        return {
            "state": task.state,
            "current": 0,
            "total": 100,
            "status": f"Task state: {task.state}",
        }


@router.post("/{run_id}/cancel", response_model=CancelRunResponse)
async def cancel_run(
    run_id: UUID,
    celery: CeleryApp,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
) -> CancelRunResponse:
    """Cancel a pending or running simulation.

    This endpoint sends a SIGTERM signal to the Celery worker, which will
    gracefully terminate the simulation at the next checkpoint.
    """
    # Get the run from database
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")

    # Verify access
    _ensure_run_access(run, user, settings)

    # Check if run is cancellable
    if run.status not in ["pending", "running"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel run with status '{run.status}'. Only pending/running runs can be cancelled.",
        )

    # Update status to 'cancelling' in database
    run.status = "cancelling"
    db.commit()

    logger.info(
        "run_cancellation_requested", run_id=str(run_id), user=user.user_id if user else None
    )

    # Revoke the Celery task with SIGTERM (terminate=True sends SIGTERM on most platforms)
    try:
        celery.control.revoke(str(run_id), terminate=True, signal="SIGTERM")
        message = "Cancellation requested. Task will terminate at next checkpoint."
        logger.info("celery_task_revoked", run_id=str(run_id))
    except Exception as e:
        logger.error("celery_revoke_failed", run_id=str(run_id), error=str(e))
        message = f"Cancellation requested but revoke failed: {e}"

    # Re-fetch the run to check for race condition
    db.refresh(run)
    if run.status not in ["pending", "running", "cancelling"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Run status changed to '{run.status}' during cancellation. Cannot cancel.",
        )

    return CancelRunResponse(
        run_id=run_id,
        status=run.status,
        message=message,
    )


# Temperature bin labels for EoL Calculator (5°F increments from -15 to 115°F)
# Note: Format includes space after comma to match calculator: "[lower, upper)"
CALCULATOR_BIN_LABELS = [f"[{i}, {i + 5})" for i in range(-15, 115, 5)]


def _extract_space_type(zone_name: str) -> str:
    """Extract space type from zone name based on naming convention.

    Zone names follow patterns like:
    - Office_1_ecac3430, Office_2_add0b8ec -> "Office"
    - Warehouse_core_e1ad2378, Warehouse_peri_1_7f46a520 -> "Warehouse"

    Returns the space type (capitalized) or "Unknown" if pattern not recognized.
    """
    zone_name_upper = zone_name.upper()
    if zone_name_upper.startswith("OFFICE"):
        return "Office"
    elif zone_name_upper.startswith("WAREHOUSE"):
        return "Warehouse"
    elif zone_name_upper.startswith("BREAKROOM"):
        return "Breakroom"
    else:
        # Fallback: try to extract first word before underscore
        parts = zone_name.split("_")
        if parts:
            return parts[0].capitalize()
        return "Unknown"


@router.get("/{run_id}/calculator-export", response_model=CalculatorExport)
async def get_calculator_export(
    run_id: UUID,
    db: DBSession,
    user: CurrentUser,
    settings: AppSettings,
    template_type: str = "AMZL",
    version: str = "1.0",
    applicable_region: str = "NA",
    city: str | None = None,
    run_period_name: str | None = None,
) -> CalculatorExport:
    """Export simulation results in EoL Calculator format.

    Transforms Quest zone results into the format expected by the HVAC End-of-Life
    Calculator spreadsheet. Returns normalized energy distributions by temperature
    bin for each zone type, grouped by space type (Warehouse, Office, etc.).

    Space types are automatically detected from zone names:
    - Zone names starting with "Office_" -> Office space type
    - Zone names starting with "Warehouse_" -> Warehouse space type
    - Zone names starting with "Breakroom_" -> Breakroom space type

    Each space type group is normalized to 100% independently.

    Building name is auto-generated as: {Location}-{Template}_{Version}_{Region}-{SpaceType}
    Example: Boston-Logan Intl AP-AMZL_1.0_NA-Office

    Args:
        run_id: Simulation run ID
        template_type: Template type identifier (default: AMZL)
        version: Version identifier (default: 1.0)
        applicable_region: Region - NA or EU (default: NA)
        city: City/location name (default: derived from weather file)
        run_period_name: Specific run period to export (default: first available)
    """
    # Verify run exists and user has access
    run = db.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    _ensure_run_access(run, user, settings)

    # Check run is completed
    if run.status != "completed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot export calculator data for run with status '{run.status}'. Run must be completed.",
        )

    # Validate run params
    if not run.params:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Run has no parameters stored",
        )
    try:
        sim_params = SimulationParams(**run.params)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid simulation parameters: {e}",
        ) from e

    # Get city/location from weather file if not provided
    export_city = city or ""
    if not export_city:
        # Try to find weather file and get city
        weather = None
        try:
            weather_uuid = UUID(sim_params.weather_file_id)
            weather = db.get(WeatherFile, weather_uuid)
        except ValueError:
            weather = db.exec(
                select(WeatherFile).where(WeatherFile.wmo_station == sim_params.weather_file_id)
            ).first()
        if weather and weather.city:
            export_city = weather.city

    # Generate design_space_file from simulation params (include all space types)
    design_space_parts = [template_type]
    for space_type_name, space_type_params in sim_params.space_type_params.items():
        prefix = space_type_name.lower()[:3]  # e.g., "off" for Office, "war" for Warehouse
        design_space_parts.extend(
            [
                f"{prefix}_roof={space_type_params.roof_u_value_w_per_m2_k}",
                f"{prefix}_wall={space_type_params.wall_u_value_w_per_m2_k}",
                f"{prefix}_lpd={space_type_params.lighting_power_density_w_per_m2}",
                f"{prefix}_epd={space_type_params.equipment_power_density_w_per_m2}",
                f"{prefix}_htg={space_type_params.heating_setpoint_c}",
                f"{prefix}_clg={space_type_params.cooling_setpoint_c}",
            ]
        )
    design_space_file = "_".join(design_space_parts)

    # Get zone results for this run
    query = select(ZoneResult).where(ZoneResult.run_id == run_id)
    if run_period_name:
        query = query.where(ZoneResult.run_period_name == run_period_name)
    zone_results = db.exec(query).all()

    if not zone_results:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No zone results found for this run",
        )

    # If no run_period specified, use the first one found
    if not run_period_name:
        run_period_name = zone_results[0].run_period_name
        zone_results = [z for z in zone_results if z.run_period_name == run_period_name]

    # Filter out "building" aggregate and group zones by space type
    individual_zones = [z for z in zone_results if z.zone_type != "building"]

    # Group zones by space type (derived from zone name)
    zones_by_space_type: dict[str, list[ZoneResult]] = {}
    for zone in individual_zones:
        space_type = _extract_space_type(zone.zone_name)
        if space_type not in zones_by_space_type:
            zones_by_space_type[space_type] = []
        zones_by_space_type[space_type].append(zone)

    export_notes: list[str] = []
    ventilation_estimated = False

    # Check for ventilation data availability
    has_vent_data = any(
        z.demand_bins and z.demand_bins.get("ventilation_heating") for z in zone_results
    )
    if not has_vent_data:
        ventilation_estimated = True
        export_notes.append(
            "Ventilation loads estimated at 25% of total (EnergyPlus ventilation data not available)"
        )

    # Default ventilation fraction when estimation is needed
    estimated_vent_fraction = 0.25

    # Build export rows
    heating_splits: list[CalculatorExportRow] = []
    cooling_splits: list[CalculatorExportRow] = []
    ratios: list[CalculatorRatios] = []

    # Track all space types for top-level summary
    all_space_types: list[str] = sorted(zones_by_space_type.keys())

    # Calculate total building cooling for area_ratio calculation across all space types
    total_building_cooling = sum(z.coincident_peak_cool_w for z in individual_zones)

    # Process each space type group independently (each sums to 100%)
    for space_type in all_space_types:
        space_zones = zones_by_space_type[space_type]

        # Generate building_name for this space type
        template_version_region = f"{template_type}_{version}_{applicable_region}"
        building_name = f"{export_city}-{template_version_region}-{space_type}"

        # Separate zones by type within this space type
        core_zones = [z for z in space_zones if z.zone_type == "core"]
        perimeter_zones = [z for z in space_zones if z.zone_type == "perimeter"]

        # Initialize raw bin accumulators for this space type
        core_heating_raw: dict[str, float] = dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
        core_cooling_raw: dict[str, float] = dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
        core_vent_heating_raw: dict[str, float] = dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
        core_vent_cooling_raw: dict[str, float] = dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
        perim_heating_raw: dict[str, float] = dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
        perim_cooling_raw: dict[str, float] = dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
        perim_vent_heating_raw: dict[str, float] = dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
        perim_vent_cooling_raw: dict[str, float] = dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)

        # Collect core zone raw values
        for zone in core_zones:
            if zone.demand_bins:
                fahrenheit_bins = zone.demand_bins.get("fahrenheit", {})
                for label in CALCULATOR_BIN_LABELS:
                    bin_data = fahrenheit_bins.get(label, {})
                    if isinstance(bin_data, dict):
                        core_heating_raw[label] += bin_data.get("heating_kwh", 0.0)
                        core_cooling_raw[label] += bin_data.get("cooling_kwh", 0.0)

                # Extract ventilation bins if available
                if zone.demand_bins.get("ventilation_heating"):
                    for label in CALCULATOR_BIN_LABELS:
                        core_vent_heating_raw[label] += zone.demand_bins["ventilation_heating"].get(
                            label, 0.0
                        )
                        core_vent_cooling_raw[label] += zone.demand_bins["ventilation_cooling"].get(
                            label, 0.0
                        )

        # Collect perimeter zone raw values
        for zone in perimeter_zones:
            if zone.demand_bins:
                fahrenheit_bins = zone.demand_bins.get("fahrenheit", {})
                for label in CALCULATOR_BIN_LABELS:
                    bin_data = fahrenheit_bins.get(label, {})
                    if isinstance(bin_data, dict):
                        perim_heating_raw[label] += bin_data.get("heating_kwh", 0.0)
                        perim_cooling_raw[label] += bin_data.get("cooling_kwh", 0.0)

                if zone.demand_bins.get("ventilation_heating"):
                    for label in CALCULATOR_BIN_LABELS:
                        perim_vent_heating_raw[label] += zone.demand_bins[
                            "ventilation_heating"
                        ].get(label, 0.0)
                        perim_vent_cooling_raw[label] += zone.demand_bins[
                            "ventilation_cooling"
                        ].get(label, 0.0)

        # Calculate space type totals for normalization (each space type sums to 100%)
        # Note: Do NOT adjust totals for ventilation - the fractions handle that
        space_total_heating = sum(core_heating_raw.values()) + sum(perim_heating_raw.values())
        space_total_cooling = sum(core_cooling_raw.values()) + sum(perim_cooling_raw.values())

        # Calculate total cooling for ratio calculations within this space type
        space_total_cooling_peak = sum(z.coincident_peak_cool_w for z in space_zones)

        # Generate template version keys for ratios
        template_version_region_space = f"{template_version_region}_{space_type}"
        template_version_region_city_space = f"{template_version_region}_{export_city}_{space_type}"

        # Process Core zones for this space type
        if core_zones:
            if ventilation_estimated:
                core_heating_norm = {
                    k: v / space_total_heating * (1 - estimated_vent_fraction)
                    if space_total_heating > 0
                    else 0.0
                    for k, v in core_heating_raw.items()
                }
                core_cooling_norm = {
                    k: v / space_total_cooling * (1 - estimated_vent_fraction)
                    if space_total_cooling > 0
                    else 0.0
                    for k, v in core_cooling_raw.items()
                }
                core_vent_heating_norm = {
                    k: v / space_total_heating * estimated_vent_fraction
                    if space_total_heating > 0
                    else 0.0
                    for k, v in core_heating_raw.items()
                }
                core_vent_cooling_norm = {
                    k: v / space_total_cooling * estimated_vent_fraction
                    if space_total_cooling > 0
                    else 0.0
                    for k, v in core_cooling_raw.items()
                }
            else:
                core_heating_norm = (
                    {k: v / space_total_heating for k, v in core_heating_raw.items()}
                    if space_total_heating > 0
                    else dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
                )
                core_cooling_norm = (
                    {k: v / space_total_cooling for k, v in core_cooling_raw.items()}
                    if space_total_cooling > 0
                    else dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
                )
                core_vent_heating_norm = (
                    {k: v / space_total_heating for k, v in core_vent_heating_raw.items()}
                    if space_total_heating > 0
                    else dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
                )
                core_vent_cooling_norm = (
                    {k: v / space_total_cooling for k, v in core_vent_cooling_raw.items()}
                    if space_total_cooling > 0
                    else dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
                )

            heating_splits.extend(
                (
                    CalculatorExportRow(
                        building_name=building_name,
                        space_type=space_type,
                        source="Core",
                        template_type=template_type,
                        version=version,
                        applicable_region=applicable_region,
                        city=export_city,
                        design_space_file=design_space_file,
                        bin_values=core_heating_norm,
                    ),
                    CalculatorExportRow(
                        building_name=building_name,
                        space_type=space_type,
                        source="Ventilation_Core",
                        template_type=template_type,
                        version=version,
                        applicable_region=applicable_region,
                        city=export_city,
                        design_space_file=design_space_file,
                        bin_values=core_vent_heating_norm,
                    ),
                )
            )
            cooling_splits.extend(
                (
                    CalculatorExportRow(
                        building_name=building_name,
                        space_type=space_type,
                        source="Core",
                        template_type=template_type,
                        version=version,
                        applicable_region=applicable_region,
                        city=export_city,
                        design_space_file=design_space_file,
                        bin_values=core_cooling_norm,
                    ),
                    CalculatorExportRow(
                        building_name=building_name,
                        space_type=space_type,
                        source="Ventilation_Core",
                        template_type=template_type,
                        version=version,
                        applicable_region=applicable_region,
                        city=export_city,
                        design_space_file=design_space_file,
                        bin_values=core_vent_cooling_norm,
                    ),
                )
            )

        # Process Perimeter zones for this space type
        if perimeter_zones:
            if ventilation_estimated:
                perim_heating_norm = {
                    k: v / space_total_heating * (1 - estimated_vent_fraction)
                    if space_total_heating > 0
                    else 0.0
                    for k, v in perim_heating_raw.items()
                }
                perim_cooling_norm = {
                    k: v / space_total_cooling * (1 - estimated_vent_fraction)
                    if space_total_cooling > 0
                    else 0.0
                    for k, v in perim_cooling_raw.items()
                }
                perim_vent_heating_norm = {
                    k: v / space_total_heating * estimated_vent_fraction
                    if space_total_heating > 0
                    else 0.0
                    for k, v in perim_heating_raw.items()
                }
                perim_vent_cooling_norm = {
                    k: v / space_total_cooling * estimated_vent_fraction
                    if space_total_cooling > 0
                    else 0.0
                    for k, v in perim_cooling_raw.items()
                }
            else:
                perim_heating_norm = (
                    {k: v / space_total_heating for k, v in perim_heating_raw.items()}
                    if space_total_heating > 0
                    else dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
                )
                perim_cooling_norm = (
                    {k: v / space_total_cooling for k, v in perim_cooling_raw.items()}
                    if space_total_cooling > 0
                    else dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
                )
                perim_vent_heating_norm = (
                    {k: v / space_total_heating for k, v in perim_vent_heating_raw.items()}
                    if space_total_heating > 0
                    else dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
                )
                perim_vent_cooling_norm = (
                    {k: v / space_total_cooling for k, v in perim_vent_cooling_raw.items()}
                    if space_total_cooling > 0
                    else dict.fromkeys(CALCULATOR_BIN_LABELS, 0.0)
                )

            heating_splits.extend(
                (
                    CalculatorExportRow(
                        building_name=building_name,
                        space_type=space_type,
                        source="Perim",
                        template_type=template_type,
                        version=version,
                        applicable_region=applicable_region,
                        city=export_city,
                        design_space_file=design_space_file,
                        bin_values=perim_heating_norm,
                    ),
                    CalculatorExportRow(
                        building_name=building_name,
                        space_type=space_type,
                        source="Ventilation_Perim",
                        template_type=template_type,
                        version=version,
                        applicable_region=applicable_region,
                        city=export_city,
                        design_space_file=design_space_file,
                        bin_values=perim_vent_heating_norm,
                    ),
                )
            )
            cooling_splits.extend(
                (
                    CalculatorExportRow(
                        building_name=building_name,
                        space_type=space_type,
                        source="Perim",
                        template_type=template_type,
                        version=version,
                        applicable_region=applicable_region,
                        city=export_city,
                        design_space_file=design_space_file,
                        bin_values=perim_cooling_norm,
                    ),
                    CalculatorExportRow(
                        building_name=building_name,
                        space_type=space_type,
                        source="Ventilation_Perim",
                        template_type=template_type,
                        version=version,
                        applicable_region=applicable_region,
                        city=export_city,
                        design_space_file=design_space_file,
                        bin_values=perim_vent_cooling_norm,
                    ),
                )
            )

        # Add ONE ratio entry per space type (area_ratio sums to 100% across all space types)
        # Note: area_ratio uses cooling load as proxy for floor area (sums to 1.0)
        # cooling_ratio = cooling_energy / (cooling_energy + heating_energy) for this space type
        space_total_cooling_energy = space_total_cooling  # Already calculated above
        space_total_heating_energy = space_total_heating  # Already calculated above
        space_total_energy = space_total_cooling_energy + space_total_heating_energy

        ratios.append(
            CalculatorRatios(
                building_name=building_name,
                template_version_region=template_version_region,
                template_version_region_space=template_version_region_space,
                template_version_region_city_space=template_version_region_city_space,
                city=export_city,
                design_space_file=design_space_file,
                area_ratio=(
                    space_total_cooling_peak / total_building_cooling
                    if total_building_cooling > 0
                    else 1.0 / len(all_space_types)
                ),
                cooling_ratio=(
                    space_total_cooling_energy / space_total_energy
                    if space_total_energy > 0
                    else 0.5
                ),
            )
        )

    # Peak splits use same distribution as energy but exclude ventilation rows
    # (Peak splits only include Core and Perim, not Ventilation_Core/Perim)
    peak_heating_splits = [
        row for row in heating_splits if not row.source.startswith("Ventilation")
    ]
    peak_cooling_splits = [
        row for row in cooling_splits if not row.source.startswith("Ventilation")
    ]

    # Use first space type for top-level summary (or combined name)
    summary_space_type = all_space_types[0] if all_space_types else "Unknown"
    template_version_region = f"{template_type}_{version}_{applicable_region}"
    summary_building_name = f"{export_city}-{template_version_region}-{summary_space_type}"

    return CalculatorExport(
        run_id=run_id,
        building_name=summary_building_name,
        space_type=summary_space_type,
        heating_zone_splits=heating_splits,
        cooling_zone_splits=cooling_splits,
        peak_heating_zone_splits=peak_heating_splits,
        peak_cooling_zone_splits=peak_cooling_splits,
        ratios=ratios,
        ventilation_estimated=ventilation_estimated,
        export_notes=export_notes,
    )
