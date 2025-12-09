"""API routes for IDF template metadata."""

from celery.exceptions import TimeoutError as CeleryTimeoutError
from fastapi import APIRouter, HTTPException

from app.deps import CeleryApp
from core.dto import SpaceTypeParams, TemplateMetadataResponse

router = APIRouter(prefix="/templates", tags=["templates"])

# Timeout for Celery task calls (seconds)
TASK_TIMEOUT = 10

# OpenAPI example data
_EXAMPLE_SPACE_TYPE_PARAMS = {
    "roof_u_value_w_per_m2_k": 0.25,
    "wall_u_value_w_per_m2_k": 0.35,
    "lighting_power_density_w_per_m2": 11.0,
    "equipment_power_density_w_per_m2": 8.0,
    "infiltration_rate_m3_per_s_per_m2": 0.0003,
    "ventilation_rate_m3_per_s_per_m2": 0.003,
    "heating_setpoint_c": 21.0,
    "heating_setback_delta_c": -3.0,
    "cooling_setpoint_c": 24.0,
    "cooling_setback_delta_c": 2.0,
}

_EXAMPLE_WAREHOUSE_PARAMS = {
    "roof_u_value_w_per_m2_k": 0.35,
    "wall_u_value_w_per_m2_k": 0.50,
    "lighting_power_density_w_per_m2": 7.0,
    "equipment_power_density_w_per_m2": 3.0,
    "infiltration_rate_m3_per_s_per_m2": 0.0004,
    "ventilation_rate_m3_per_s_per_m2": 0.002,
    "heating_setpoint_c": 15.5,
    "heating_setback_delta_c": -5.0,
    "cooling_setpoint_c": 27.0,
    "cooling_setback_delta_c": 3.0,
}


@router.get(
    "",
    response_model=list[str],
    responses={
        200: {
            "description": "List of available template names",
            "content": {"application/json": {"example": ["AMZL_v0"]}},
        },
        503: {
            "description": "Worker unavailable",
            "content": {"application/json": {"example": {"detail": "Worker unavailable"}}},
        },
    },
)
async def list_templates(celery: CeleryApp) -> list[str]:
    """
    List all available IDF templates.

    Returns templates that have both an IDF file and valid metadata with space types.
    """
    try:
        task = celery.send_task("worker.tasks.list_templates")
        result: list[str] = task.get(timeout=TASK_TIMEOUT)
        return result
    except CeleryTimeoutError as e:
        raise HTTPException(status_code=503, detail="Worker unavailable") from e


@router.get(
    "/{template_name}/metadata",
    response_model=TemplateMetadataResponse,
    responses={
        200: {
            "description": "Template metadata with space types and default parameters",
            "content": {
                "application/json": {
                    "example": {
                        "template_name": "AMZL_v0",
                        "description": "Amazon Last Mile Delivery Station",
                        "readme": "**Template Assumptions**\n\n- Single-story building\n- VAV HVAC system",
                        "space_types": ["Office", "Warehouse"],
                        "default_params": {
                            "Office": _EXAMPLE_SPACE_TYPE_PARAMS,
                            "Warehouse": _EXAMPLE_WAREHOUSE_PARAMS,
                        },
                    }
                }
            },
        },
        404: {
            "description": "Template not found",
            "content": {
                "application/json": {
                    "example": {
                        "detail": "Template 'unknown_template' not found or has no space types defined"
                    }
                }
            },
        },
        503: {
            "description": "Worker unavailable",
            "content": {"application/json": {"example": {"detail": "Worker unavailable"}}},
        },
    },
)
async def get_template_metadata(template_name: str, celery: CeleryApp) -> TemplateMetadataResponse:
    """
    Get metadata for an IDF template including available space types.

    Args:
        template_name: Name of the template (e.g., "AMZL_v0")

    Returns:
        Template metadata including space types and default parameters
    """
    try:
        task = celery.send_task("worker.tasks.get_template_metadata", args=[template_name])
        result: dict[str, object] = task.get(timeout=TASK_TIMEOUT)
    except CeleryTimeoutError as e:
        raise HTTPException(status_code=503, detail="Worker unavailable") from e

    if not result.get("space_types"):
        raise HTTPException(
            status_code=404,
            detail=f"Template '{template_name}' not found or has no space types defined",
        )

    # Convert default_params dicts back to SpaceTypeParams
    default_params_raw = result.get("default_params", {})
    default_params = {
        k: SpaceTypeParams(**v)  # type: ignore[arg-type]
        for k, v in default_params_raw.items()  # type: ignore[union-attr]
    }

    return TemplateMetadataResponse(
        template_name=template_name,
        description=result.get("description"),  # type: ignore[arg-type]
        readme=result.get("readme"),  # type: ignore[arg-type]
        space_types=result.get("space_types", []),  # type: ignore[arg-type]
        default_params=default_params,
    )


@router.get(
    "/{template_name}/space-types",
    response_model=list[str],
    responses={
        200: {
            "description": "List of available space types",
            "content": {"application/json": {"example": ["Office", "Warehouse"]}},
        },
        404: {
            "description": "Template not found",
            "content": {
                "application/json": {
                    "example": {
                        "detail": "Template 'unknown_template' not found or has no space types defined"
                    }
                }
            },
        },
        503: {
            "description": "Worker unavailable",
            "content": {"application/json": {"example": {"detail": "Worker unavailable"}}},
        },
    },
)
async def get_template_space_types(template_name: str, celery: CeleryApp) -> list[str]:
    """
    Get available space types for a template.

    Args:
        template_name: Name of the template (e.g., "AMZL_v0")

    Returns:
        List of space type names
    """
    try:
        task = celery.send_task("worker.tasks.get_template_space_types", args=[template_name])
        space_types: list[str] = task.get(timeout=TASK_TIMEOUT)
    except CeleryTimeoutError as e:
        raise HTTPException(status_code=503, detail="Worker unavailable") from e

    if not space_types:
        raise HTTPException(
            status_code=404,
            detail=f"Template '{template_name}' not found or has no space types defined",
        )

    return space_types


@router.get(
    "/{template_name}/space-types/{space_type}/defaults",
    response_model=SpaceTypeParams,
    responses={
        200: {
            "description": "Default parameters for the space type",
            "content": {
                "application/json": {
                    "examples": {
                        "office": {
                            "summary": "Office space type defaults",
                            "value": _EXAMPLE_SPACE_TYPE_PARAMS,
                        },
                        "warehouse": {
                            "summary": "Warehouse space type defaults",
                            "value": _EXAMPLE_WAREHOUSE_PARAMS,
                        },
                    }
                }
            },
        },
        404: {
            "description": "Space type not found",
            "content": {
                "application/json": {
                    "example": {"detail": "Space type 'Unknown' not found in template 'AMZL_v0'"}
                }
            },
        },
        503: {
            "description": "Worker unavailable",
            "content": {"application/json": {"example": {"detail": "Worker unavailable"}}},
        },
    },
)
async def get_space_type_defaults(
    template_name: str, space_type: str, celery: CeleryApp
) -> SpaceTypeParams:
    """
    Get default parameters for a specific space type.

    Args:
        template_name: Name of the template
        space_type: Name of the space type (e.g., "Office", "Warehouse")

    Returns:
        Default parameters for the space type
    """
    try:
        task = celery.send_task(
            "worker.tasks.get_space_type_defaults", args=[template_name, space_type]
        )
        result: dict[str, object] | None = task.get(timeout=TASK_TIMEOUT)
    except CeleryTimeoutError as e:
        raise HTTPException(status_code=503, detail="Worker unavailable") from e

    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Space type '{space_type}' not found in template '{template_name}'",
        )

    return SpaceTypeParams(**result)  # type: ignore[arg-type]
