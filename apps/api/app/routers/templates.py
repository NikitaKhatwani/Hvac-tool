"""API routes for IDF template metadata."""

from fastapi import APIRouter, HTTPException

from core.dto import SpaceTypeParams, TemplateMetadataResponse
from simulator.templating import (
    get_default_space_type_params,
    get_space_types,
    list_available_templates,
    load_template_metadata,
)

router = APIRouter(prefix="/templates", tags=["templates"])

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
    },
)
async def list_templates() -> list[str]:
    """
    List all available IDF templates.

    Returns templates that have both an IDF file and valid metadata with space types.
    """
    return list_available_templates()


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
    },
)
async def get_template_metadata(template_name: str) -> TemplateMetadataResponse:
    """
    Get metadata for an IDF template including available space types.

    Args:
        template_name: Name of the template (e.g., "AMZL_v0")

    Returns:
        Template metadata including space types and default parameters
    """
    metadata = load_template_metadata(template_name)

    if not metadata.get("space_types"):
        raise HTTPException(
            status_code=404,
            detail=f"Template '{template_name}' not found or has no space types defined",
        )

    default_params = get_default_space_type_params(template_name)

    return TemplateMetadataResponse(
        template_name=template_name,
        space_types=metadata.get("space_types", []),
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
    },
)
async def get_template_space_types(template_name: str) -> list[str]:
    """
    Get available space types for a template.

    Args:
        template_name: Name of the template (e.g., "AMZL_v0")

    Returns:
        List of space type names
    """
    space_types = get_space_types(template_name)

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
    },
)
async def get_space_type_defaults(template_name: str, space_type: str) -> SpaceTypeParams:
    """
    Get default parameters for a specific space type.

    Args:
        template_name: Name of the template
        space_type: Name of the space type (e.g., "Office", "Warehouse")

    Returns:
        Default parameters for the space type
    """
    default_params = get_default_space_type_params(template_name)

    if space_type not in default_params:
        raise HTTPException(
            status_code=404,
            detail=f"Space type '{space_type}' not found in template '{template_name}'",
        )

    return default_params[space_type]
