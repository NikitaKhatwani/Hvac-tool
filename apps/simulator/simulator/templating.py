"""IDF templating using Jinja2."""

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from core.logging import get_logger

logger = get_logger(__name__)

# Template directory
TEMPLATE_DIR = Path(__file__).parent / "idf_templates"


def render_idf(params: dict[str, Any]) -> str:
    """
    Render IDF file from Jinja2 template with given parameters.

    Args:
        params: Building parameters (geometry, envelope, HVAC, etc.)

    Returns:
        Rendered IDF content as string
    """
    # Set up Jinja2 environment
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(),
        trim_blocks=True,
        lstrip_blocks=True,
    )

    # Load template
    template = env.get_template("RefBldgWarehouseNew2004_Chicago.idf")

    # Extract setpoint parameters (with defaults)
    heating_setpoint_c = params.get("heating_setpoint_c", 21.0)
    heating_setback_delta_c = params.get("heating_setback_delta_c", -5.0)
    cooling_setpoint_c = params.get("cooling_setpoint_c", 24.0)
    cooling_setback_delta_c = params.get("cooling_setback_delta_c", 3.0)

    # Calculate occupied and unoccupied setpoints
    heating_setpoint_occupied_c = heating_setpoint_c
    heating_setpoint_unoccupied_c = heating_setpoint_c + heating_setback_delta_c
    cooling_setpoint_occupied_c = cooling_setpoint_c
    cooling_setpoint_unoccupied_c = cooling_setpoint_c + cooling_setback_delta_c

    # Add computed parameters
    context = {
        **params,
        "perimeter_depth": 4.0,  # meters
        "floor_to_floor_height": 3.5,  # meters
        "num_floors": 1,
        # Temperature setpoints in Celsius for EnergyPlus
        "heating_setpoint_occupied_c": heating_setpoint_occupied_c,
        "heating_setpoint_unoccupied_c": heating_setpoint_unoccupied_c,
        "cooling_setpoint_occupied_c": cooling_setpoint_occupied_c,
        "cooling_setpoint_unoccupied_c": cooling_setpoint_unoccupied_c,
    }

    # Render
    idf_content = template.render(**context)
    logger.info("idf_rendered", param_count=len(params))

    result: str = idf_content
    return result
