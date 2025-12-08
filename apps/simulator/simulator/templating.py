"""IDF templating using Jinja2."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from core.dto import SimulationParams, SpaceTypeParams
from core.logging import get_logger

logger = get_logger(__name__)

# Template directory
TEMPLATE_DIR = Path(__file__).parent / "idf_templates"

# Default template name
DEFAULT_TEMPLATE = "AMZL_v0"


def list_available_templates() -> list[str]:
    """List all available IDF templates.

    A template is considered available if it has both:
    - An IDF file (e.g., AMZL_v0.idf)
    - A metadata JSON file with space_types defined (e.g., AMZL_v0_metadata.json)

    Returns:
        List of template names (without extension)
    """
    templates: list[str] = []

    # Find all metadata files
    for metadata_path in TEMPLATE_DIR.glob("*_metadata.json"):
        template_name = metadata_path.stem.replace("_metadata", "")
        idf_path = TEMPLATE_DIR / f"{template_name}.idf"

        # Check if corresponding IDF exists
        if not idf_path.exists():
            logger.debug("template_missing_idf", template=template_name)
            continue

        # Check if metadata has space_types defined
        try:
            with open(metadata_path) as f:
                metadata = json.load(f)
            if metadata.get("space_types"):
                templates.append(template_name)
            else:
                logger.debug("template_no_space_types", template=template_name)
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("template_metadata_invalid", template=template_name, error=str(e))

    templates.sort()
    logger.debug("available_templates", count=len(templates), templates=templates)
    return templates


def load_template_metadata(template_name: str = DEFAULT_TEMPLATE) -> dict[str, Any]:
    """Load metadata for a template including space types and defaults.

    Args:
        template_name: Name of the template (without extension)

    Returns:
        Dict with template metadata including space_types, default_params, etc.
        Returns empty defaults if metadata file doesn't exist.
    """
    metadata_path = TEMPLATE_DIR / f"{template_name}_metadata.json"

    if not metadata_path.exists():
        logger.warning("template_metadata_not_found", template=template_name)
        return {
            "template_name": template_name,
            "space_types": [],
            "default_params": {},
            "zone_space_type_mapping": {},
        }

    with open(metadata_path) as f:
        metadata = json.load(f)

    logger.debug("template_metadata_loaded", template=template_name)
    return metadata


def get_space_types(template_name: str = DEFAULT_TEMPLATE) -> list[str]:
    """Get available space types for a template.

    Args:
        template_name: Name of the template

    Returns:
        List of space type names (e.g., ["Office", "Warehouse"])
    """
    metadata = load_template_metadata(template_name)
    space_types: list[str] = metadata.get("space_types", [])
    return space_types


def get_default_space_type_params(
    template_name: str = DEFAULT_TEMPLATE,
) -> dict[str, SpaceTypeParams]:
    """Get default parameters for each space type in a template.

    Args:
        template_name: Name of the template

    Returns:
        Dict mapping space type names to SpaceTypeParams with defaults
    """
    metadata = load_template_metadata(template_name)
    default_params = metadata.get("default_params", {})

    result: dict[str, SpaceTypeParams] = {}
    for space_type in metadata.get("space_types", []):
        params_dict = default_params.get(space_type, {})
        result[space_type] = SpaceTypeParams(**params_dict)

    return result


def render_idf(params: SimulationParams, template_name: str = DEFAULT_TEMPLATE) -> str:
    """Render IDF file from Jinja2 template with given parameters.

    Args:
        params: Simulation parameters including space_type_params
        template_name: Name of the template to render

    Returns:
        Rendered IDF content as string

    Raises:
        ValueError: If space_type_params doesn't match template requirements
    """
    # Validate provided space types match template requirements
    metadata = load_template_metadata(template_name)
    expected_types = set(metadata.get("space_types", []))
    provided_types = set(params.space_type_params.keys())

    missing = expected_types - provided_types
    if missing:
        raise ValueError(f"Missing required space types for template '{template_name}': {missing}")

    extra = provided_types - expected_types
    if extra:
        raise ValueError(f"Unknown space types for template '{template_name}': {extra}")

    # Set up Jinja2 environment
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(),
        trim_blocks=True,
        lstrip_blocks=True,
    )

    # Load template
    template = env.get_template(f"{template_name}.idf")

    # Convert SpaceTypeParams to dict with computed setpoints for Jinja2 context
    space_type_params_dict: dict[str, dict[str, Any]] = {}
    for st, st_params in params.space_type_params.items():
        st_dict = st_params.model_dump()
        # Compute occupied/unoccupied setpoints
        st_dict["heating_setpoint_occupied_c"] = st_dict["heating_setpoint_c"]
        st_dict["heating_setpoint_unoccupied_c"] = (
            st_dict["heating_setpoint_c"] + st_dict["heating_setback_delta_c"]
        )
        st_dict["cooling_setpoint_occupied_c"] = st_dict["cooling_setpoint_c"]
        st_dict["cooling_setpoint_unoccupied_c"] = (
            st_dict["cooling_setpoint_c"] + st_dict["cooling_setback_delta_c"]
        )
        # Compute SAT reset temperatures for SetpointManager:Warmest
        # Minimum SAT = MIN(10°C, cooling_setpoint - 11.1°C) - caps cold supply
        # Maximum SAT = MAX(21.1°C, Minimum SAT + 2.8°C) - ensures comfortable reset range
        st_dict["sat_reset_min_c"] = min(10.0, st_dict["cooling_setpoint_c"] - 11.1)
        st_dict["sat_reset_max_c"] = max(21.1, st_dict["sat_reset_min_c"] + 2.8)
        space_type_params_dict[st] = st_dict

    # Build context from params model
    context: dict[str, Any] = {
        "weather_file_id": params.weather_file_id,
        "floor_area_m2": params.floor_area_m2,
        "aspect_ratio": params.aspect_ratio,
        "orientation_deg": params.orientation_deg,
        "perimeter_depth": 4.0,  # meters
        "floor_to_floor_height": 3.5,  # meters
        "num_floors": 1,
        "space_type_params": space_type_params_dict,
    }

    # Render
    idf_content = template.render(**context)
    logger.info(
        "idf_rendered",
        template=template_name,
        space_types=list(params.space_type_params.keys()),
    )

    return idf_content
