"""DDY file parser for extracting design day data."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path  # noqa: TC003
from typing import Any

from core.logging import get_logger

logger = get_logger(__name__)


class DesignDayType(str, Enum):
    """Categories of design days."""

    HEATING = "heating"
    COOLING = "cooling"
    OTHER = "other"


@dataclass
class DesignDay:
    """Parsed design day information."""

    name: str
    location: str
    condition_type: str  # e.g., "Ann Htg 99% Condns DB"
    day_type: DesignDayType
    month: int
    day_of_month: int
    max_dry_bulb_c: float
    humidity_condition: str
    wind_speed_m_s: float
    wind_direction_deg: int

    @property
    def short_name(self) -> str:
        """Return a shortened display name for the design day."""
        return self.condition_type

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API response."""
        return {
            "name": self.name,
            "location": self.location,
            "condition_type": self.condition_type,
            "day_type": self.day_type.value,
            "month": self.month,
            "day_of_month": self.day_of_month,
            "max_dry_bulb_c": self.max_dry_bulb_c,
            "humidity_condition": self.humidity_condition,
            "wind_speed_m_s": self.wind_speed_m_s,
            "wind_direction_deg": self.wind_direction_deg,
            "short_name": self.short_name,
        }


class DDYParseError(Exception):
    """Raised when DDY file cannot be parsed."""

    pass


# Common design day condition patterns
HEATING_PATTERNS = [
    r"Ann Htg 99\.6% Condns DB",
    r"Ann Htg 99% Condns DB",
    r"Ann Hum_n 99\.6% Condns DP=>MCDB",
    r"Ann Hum_n 99% Condns DP=>MCDB",
    r"Ann Htg Wind 99\.6% Condns WS=>MCDB",
    r"Ann Htg Wind 99% Condns WS=>MCDB",
]

COOLING_PATTERNS = [
    r"Ann Clg \.4% Condns DB=>MWB",
    r"Ann Clg 1% Condns DB=>MWB",
    r"Ann Clg 2% Condns DB=>MWB",
    r"Ann Clg \.4% Condns WB=>MDB",
    r"Ann Clg 1% Condns WB=>MDB",
    r"Ann Clg 2% Condns WB=>MDB",
    r"Ann Clg \.4% Condns DP=>MDB",
    r"Ann Clg 1% Condns DP=>MDB",
    r"Ann Clg 2% Condns DP=>MDB",
    r"Ann Clg \.4% Condns Enth=>MDB",
    r"Ann Clg 1% Condns Enth=>MDB",
    r"Ann Clg 2% Condns Enth=>MDB",
]

# Default design days for HVAC sizing
DEFAULT_HEATING_DESIGN_DAYS = [
    "Ann Htg 99% Condns DB",  # Winter 99% DB (default)
]

DEFAULT_COOLING_DESIGN_DAYS = [
    "Ann Clg 1% Condns DB=>MWB",  # Summer 1% DB (default)
]


def _classify_design_day(name: str) -> DesignDayType:
    """Classify a design day as heating, cooling, or other."""
    name_upper = name.upper()
    if "HTG" in name_upper or "HUM_N" in name_upper:
        return DesignDayType.HEATING
    if "CLG" in name_upper:
        return DesignDayType.COOLING
    return DesignDayType.OTHER


def _extract_condition_type(full_name: str, location: str) -> str:
    """Extract the condition type from a full design day name."""
    # Remove the location prefix from the name
    condition = full_name.replace(location, "").strip()
    # Clean up extra spaces
    condition = " ".join(condition.split())
    return condition


def _parse_design_day_block(block: str) -> DesignDay | None:
    """Parse a single SizingPeriod:DesignDay block."""
    lines = [line.strip() for line in block.split("\n") if line.strip()]

    if len(lines) < 15:
        return None

    try:
        # Extract name from first data line (after header)
        name_line = lines[1] if len(lines) > 1 else ""
        name_match = re.match(r"^\s*([^,]+),", name_line)
        if not name_match:
            return None

        full_name = name_match.group(1).strip()

        # Parse fields - DDY files have comma-separated values with comments
        # Keep empty fields to preserve IDD index positions
        field_values: list[str] = []
        for line in lines[1:]:
            # Split on comma, take value before comment
            if "," in line:
                value = line.split(",")[0].strip()
                field_values.append(value)
            elif ";" in line:
                # Last field ends with semicolon
                value = line.split(";")[0].strip()
                field_values.append(value)

        # Need at least 17 fields (through Wind Direction at index 16)
        if len(field_values) < 17:
            return None

        # Extract location from name (everything before "Ann" or month names)
        location_match = re.match(
            r"(.+?)\s+(Ann|January|February|March|April|May|June|July|August|September|October|November|December)",
            full_name,
        )
        location = location_match.group(1).strip() if location_match else ""

        condition_type = _extract_condition_type(full_name, location)

        # Parse numeric fields using IDD field indices (0-indexed from Name)
        # See EnergyPlus IDD SizingPeriod:DesignDay for field definitions
        month = int(field_values[1]) if field_values[1] else 1  # N1
        day_of_month = int(field_values[2]) if field_values[2] else 21  # N2
        max_dry_bulb = float(field_values[4]) if field_values[4] else 0.0  # N3

        # Humidity condition type: A5 at index 8
        humidity_condition = field_values[8] if field_values[8] else "Wetbulb"

        # Wind speed (N10) and direction (N11) at indices 15-16
        wind_speed = float(field_values[15]) if field_values[15] else 0.0
        wind_direction = int(float(field_values[16])) if field_values[16] else 0

        return DesignDay(
            name=full_name,
            location=location,
            condition_type=condition_type,
            day_type=_classify_design_day(full_name),
            month=month,
            day_of_month=day_of_month,
            max_dry_bulb_c=max_dry_bulb,
            humidity_condition=humidity_condition,
            wind_speed_m_s=wind_speed,
            wind_direction_deg=wind_direction,
        )

    except (ValueError, IndexError) as e:
        logger.warning("failed_to_parse_design_day", error=str(e), block=block[:200])
        return None


def parse_ddy_file(ddy_path: Path) -> list[DesignDay]:
    """
    Parse a DDY file and extract all design days.

    Args:
        ddy_path: Path to DDY file

    Returns:
        List of DesignDay objects

    Raises:
        DDYParseError: If file cannot be parsed
    """
    try:
        content = ddy_path.read_text(encoding="utf-8", errors="ignore")

        # Split content by SizingPeriod:DesignDay blocks
        blocks = re.split(r"SizingPeriod:DesignDay,", content, flags=re.IGNORECASE)

        design_days: list[DesignDay] = []

        for block in blocks[1:]:  # Skip first (header) section
            # Find the terminating semicolon for this IDF object.
            # Skip semicolons inside comments (e.g., "{Degrees; N=0}")
            # Pattern: semicolon followed by optional spaces, then comment, newline, or end
            end_match = re.search(r";[ \t]*(?:!|$|\n)", block)
            if end_match:
                block_content = block[: end_match.start() + 1]
                dd = _parse_design_day_block("SizingPeriod:DesignDay," + block_content)
                if dd:
                    design_days.append(dd)

        logger.info(
            "ddy_parsed",
            path=str(ddy_path),
            design_days_count=len(design_days),
        )

        return design_days

    except OSError as e:
        logger.error("ddy_read_failed", path=str(ddy_path), error=str(e))
        raise DDYParseError(f"Failed to read DDY file {ddy_path}: {e}") from e


def get_design_day_names(ddy_path: Path) -> list[str]:
    """
    Get list of design day names from a DDY file.

    Args:
        ddy_path: Path to DDY file

    Returns:
        List of design day condition type names
    """
    design_days = parse_ddy_file(ddy_path)
    return [dd.condition_type for dd in design_days]


def get_design_days_by_type(ddy_path: Path) -> dict[str, list[dict[str, Any]]]:
    """
    Get design days grouped by type (heating/cooling).

    Args:
        ddy_path: Path to DDY file

    Returns:
        Dictionary with 'heating' and 'cooling' keys containing lists of design days
    """
    design_days = parse_ddy_file(ddy_path)

    result: dict[str, list[dict[str, Any]]] = {
        "heating": [],
        "cooling": [],
    }

    for dd in design_days:
        dd_dict = dd.to_dict()
        if dd.day_type == DesignDayType.HEATING:
            result["heating"].append(dd_dict)
        elif dd.day_type == DesignDayType.COOLING:
            result["cooling"].append(dd_dict)

    return result


def extract_design_day_idf_content(ddy_path: Path, design_day_names: list[str]) -> str:
    """
    Extract IDF content for specified design days from a DDY file.

    Args:
        ddy_path: Path to DDY file
        design_day_names: List of design day condition types to extract

    Returns:
        IDF-formatted string with the selected design day objects
    """
    try:
        content = ddy_path.read_text(encoding="utf-8", errors="ignore")

        # Also extract Site:Location
        location_match = re.search(
            r"Site:Location,\s*[^;]+;",
            content,
            flags=re.IGNORECASE | re.DOTALL,
        )
        location_content = location_match.group(0) if location_match else ""

        # Extract design day blocks that match the requested names
        selected_blocks: list[str] = []

        # Split content by SizingPeriod:DesignDay to get complete blocks
        parts = re.split(r"(SizingPeriod:DesignDay,)", content, flags=re.IGNORECASE)

        # Process pairs: parts[0] is before first match, then alternating delimiter/content
        for i in range(1, len(parts), 2):
            header = parts[i]  # "SizingPeriod:DesignDay,"
            if i + 1 < len(parts):
                block_content = parts[i + 1]
                # Find the terminating semicolon for this IDF object.
                # Skip semicolons inside comments (e.g., "{Degrees; N=0}")
                # Pattern: semicolon followed by optional spaces, then comment, newline, or end
                end_match = re.search(r";[ \t]*(?:!|$|\n)", block_content)
                if end_match:
                    full_block = header + block_content[: end_match.start() + 1]

                    # Check if any of the design day names match this block
                    block_lower = full_block.lower()
                    for name in design_day_names:
                        if name.lower() in block_lower:
                            selected_blocks.append(full_block)
                            break

        # Combine location and design days
        idf_content = location_content
        if selected_blocks:
            idf_content += "\n\n" + "\n\n".join(selected_blocks)

        logger.info(
            "design_days_extracted",
            path=str(ddy_path),
            requested=design_day_names,
            found=len(selected_blocks),
        )

        return idf_content

    except OSError as e:
        logger.error("ddy_extraction_failed", path=str(ddy_path), error=str(e))
        raise DDYParseError(f"Failed to extract design days from {ddy_path}: {e}") from e
