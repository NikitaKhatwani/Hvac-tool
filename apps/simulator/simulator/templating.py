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
    template = env.get_template("2ZoneDataCenterHVAC_wEconomizer.idf")

    # Add computed parameters
    context = {
        **params,
        "perimeter_depth": 4.0,  # meters
        "floor_to_floor_height": 3.5,  # meters
        "num_floors": 1,
    }

    # Render
    idf_content = template.render(**context)
    logger.info("idf_rendered", param_count=len(params))

    result: str = idf_content
    return result
