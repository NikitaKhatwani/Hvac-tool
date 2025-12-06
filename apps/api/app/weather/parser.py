"""EPW file parser for extracting metadata."""

import re
from pathlib import Path
from typing import Any

from core.logging import get_logger

logger = get_logger(__name__)


class EPWParseError(Exception):
    """Raised when EPW file cannot be parsed."""

    pass


def parse_tmy_components(data_source: str) -> tuple[str, str | None]:
    """
    Parse EPW data_source string into TMY type and optional year range.

    EPW files contain various weather dataset types in the data_source field:
    - TMY3: US Typical Meteorological Year 3
    - TMYx 2004-2018: Extended TMY with year range
    - CWEC: Canadian Weather for Energy Calculation
    - IWEC: International Weather for Energy Calculation
    - CSWD: China Standard Weather Data
    - IGDG: Italian design reference years
    - INMET: Brazilian standard
    - ISHRAE: Indian Standard

    Args:
        data_source: Raw data_source string from EPW header

    Returns:
        Tuple of (tmy_type, tmy_years or None)

    Examples:
        >>> parse_tmy_components("TMY3")
        ('TMY3', None)
        >>> parse_tmy_components("TMYx 2004-2018")
        ('TMYx', '2004-2018')
        >>> parse_tmy_components("CWEC")
        ('CWEC', None)
    """
    data_source = data_source.strip()
    if not data_source:
        return ("", None)

    # Pattern: type followed by optional year range like "2004-2018" or "2007-2021"
    match = re.match(r"^(\S+)\s+(\d{4}-\d{4})$", data_source)
    if match:
        return match.group(1), match.group(2)

    return data_source, None


def parse_epw_metadata(file_path: Path) -> dict[str, Any]:
    """
    Parse EPW file and extract metadata.

    EPW file format (first 8 lines are header):
    Line 1: LOCATION,city,state,country,data_source,WMO,lat,lon,tz,elev
    Line 2: DESIGN CONDITIONS
    Line 3: TYPICAL/EXTREME PERIODS
    Line 4: GROUND TEMPERATURES
    Line 5: HOLIDAYS/DAYLIGHT SAVING
    Line 6: COMMENTS 1
    Line 7: COMMENTS 2
    Line 8: DATA PERIODS

    Args:
        file_path: Path to EPW file

    Returns:
        Dictionary with location, coordinates, and other metadata

    Raises:
        EPWParseError: If file cannot be parsed
    """
    try:
        with file_path.open("r", encoding="utf-8", errors="ignore") as f:
            # Read first line (LOCATION header)
            location_line = f.readline().strip()

            if not location_line.startswith("LOCATION"):
                raise EPWParseError(f"Invalid EPW file: {file_path}")

            # Parse LOCATION line
            # Format: LOCATION,city,state,country,data_source,WMO,lat,lon,tz,elev
            parts = location_line.split(",")

            if len(parts) < 10:
                raise EPWParseError(f"Incomplete LOCATION header in EPW file: {file_path}")

            city = parts[1].strip()
            state = parts[2].strip() or None
            country = parts[3].strip()
            data_source = parts[4].strip()
            wmo_station = parts[5].strip() or None
            latitude_deg = float(parts[6])
            longitude_deg = float(parts[7])
            time_zone = float(parts[8])
            elevation_m = float(parts[9])

            # Generate location name
            location_name = f"{city}, {state}, {country}" if state else f"{city}, {country}"

            # Infer climate zone from latitude (simplified heuristic)
            climate_zone = infer_climate_zone(latitude_deg, country)

            # Parse TMY type and year range from data_source
            tmy_type, tmy_years = parse_tmy_components(data_source)

            metadata = {
                "location_name": location_name,
                "city": city,
                "state": state,
                "country": country,
                "climate_zone": climate_zone,
                "latitude_deg": latitude_deg,
                "longitude_deg": longitude_deg,
                "elevation_m": elevation_m,
                "wmo_station": wmo_station,
                "time_zone": time_zone,
                "data_source": data_source,
                "tmy_type": tmy_type,
                "tmy_years": tmy_years,
            }

            logger.info(
                "epw_parsed",
                file_path=str(file_path),
                location=location_name,
                latitude_deg=latitude_deg,
                longitude_deg=longitude_deg,
            )

            return metadata

    except (OSError, ValueError, IndexError) as e:
        logger.error("epw_parse_failed", file_path=str(file_path), error=str(e))
        raise EPWParseError(f"Failed to parse EPW file {file_path}: {e}") from e


def infer_climate_zone(latitude_deg: float, country: str) -> str:
    """
    Infer ASHRAE climate zone from latitude and country.

    This is a simplified heuristic. For accurate climate zones,
    use official ASHRAE 169-2013 data or climate.onebuilding.org metadata.

    Args:
        latitude_deg: Latitude in degrees
        country: Country code or name

    Returns:
        ASHRAE climate zone (e.g., "5A", "2B")
    """
    abs_lat = abs(latitude_deg)

    # Simplified ASHRAE climate zones based on latitude
    # This is approximate and should be refined with actual data

    # Very Hot zones (0-15°)
    if abs_lat < 15:
        return "1A"  # Very Hot, Humid

    # Hot zones (15-30°)
    elif abs_lat < 30:
        if "US" in country.upper() and latitude_deg > 0:
            # Southern US: differentiate humid (A) vs dry (B)
            return "2A"  # Hot, Humid (default)
        return "2A"

    # Warm zones (30-40°)
    elif abs_lat < 40:
        if "US" in country.upper():
            return "3A"  # Warm, Humid
        return "3A"

    # Mixed/Cool zones (40-50°)
    elif abs_lat < 50:
        if "US" in country.upper():
            return "4A"  # Mixed, Humid
        return "4A"

    # Cool zones (50-60°)
    elif abs_lat < 60:
        return "5A"  # Cool, Humid

    # Cold zones (60-70°)
    elif abs_lat < 70:
        return "6A"  # Cold, Humid

    # Very Cold zones (70+)
    else:
        return "7"  # Very Cold


def validate_epw_file(file_path: Path) -> bool:
    """
    Validate that a file is a valid EPW format.

    Args:
        file_path: Path to file

    Returns:
        True if valid EPW file, False otherwise
    """
    try:
        if not file_path.exists():
            return False

        with file_path.open("r", encoding="utf-8", errors="ignore") as f:
            first_line = f.readline()
            return first_line.startswith("LOCATION")

    except OSError:
        return False


def extract_file_info(file_path: Path) -> dict[str, Any]:
    """
    Extract basic file information.

    Args:
        file_path: Path to file

    Returns:
        Dictionary with file size and other info
    """
    stat = file_path.stat()
    return {
        "file_size_bytes": stat.st_size,
        "file_name": file_path.name,
    }
