"""DDY file injection into IDF files for design day configuration."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path  # noqa: TC003

from core.logging import get_logger

logger = get_logger(__name__)


class DDYInjectionError(Exception):
    """Raised when DDY injection fails."""

    pass


@dataclass
class DesignDaySelection:
    """Configuration for design day selections from a DDY file.

    Attributes:
        heating: List of heating design day condition types to extract.
        cooling: List of cooling design day condition types to extract.
    """

    heating: list[str] = field(default_factory=lambda: ["Ann Htg 99% Condns DB"])
    cooling: list[str] = field(default_factory=lambda: ["Ann Clg 1% Condns DB=>MWB"])

    @property
    def all_names(self) -> list[str]:
        """Return combined list of all design day names."""
        return self.heating + self.cooling


def _extract_design_day_blocks(ddy_content: str, design_day_names: list[str]) -> list[str]:
    """
    Extract SizingPeriod:DesignDay blocks matching the specified names.

    Args:
        ddy_content: Full DDY file content
        design_day_names: List of design day condition types to match

    Returns:
        List of matched design day block strings
    """
    matched_blocks: list[str] = []

    # Split content by SizingPeriod:DesignDay to get complete blocks
    # Use capturing group to preserve the delimiter
    parts = re.split(r"(SizingPeriod:DesignDay,)", ddy_content, flags=re.IGNORECASE)

    # Process pairs: parts[0] is before first match, then alternating delimiter/content
    for i in range(1, len(parts), 2):
        header = parts[i]  # "SizingPeriod:DesignDay,"
        if i + 1 < len(parts):
            content = parts[i + 1]
            # Find the terminating semicolon for this IDF object.
            # In IDF format, the terminating semicolon appears after a field value,
            # typically followed by whitespace, a comment (!-), or end of content.
            # We need to skip semicolons that appear inside comments (e.g., "{Degrees; N=0}")
            # Pattern: semicolon followed by optional spaces, then either comment, newline, or end
            end_match = re.search(r";[ \t]*(?:!|$|\n)", content)
            if end_match:
                # Include up to and including the semicolon
                block_content = content[: end_match.start() + 1]
                full_block = header + block_content

                # Check if any of the design day names match this block (case-insensitive)
                block_lower = full_block.lower()
                for name in design_day_names:
                    if name.lower() in block_lower:
                        matched_blocks.append(full_block)
                        break

    return matched_blocks


def _extract_site_location(ddy_content: str) -> str | None:
    """
    Extract Site:Location object from DDY content.

    Args:
        ddy_content: Full DDY file content

    Returns:
        Site:Location block string, or None if not found
    """
    match = re.search(
        r"(Site:Location,\s*[^;]+;)",
        ddy_content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return match.group(1) if match else None


def _remove_existing_design_days(idf_content: str) -> str:
    """
    Remove all existing SizingPeriod:DesignDay objects from IDF content.

    Args:
        idf_content: Full IDF file content

    Returns:
        IDF content with design days removed
    """
    # Remove all SizingPeriod:DesignDay blocks
    cleaned = re.sub(
        r"SizingPeriod:DesignDay,\s*[^;]*;",
        "",
        idf_content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    # Clean up extra blank lines
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned


def _remove_existing_site_location(idf_content: str) -> str:
    """
    Remove existing Site:Location object from IDF content.

    Args:
        idf_content: Full IDF file content

    Returns:
        IDF content with Site:Location removed
    """
    cleaned = re.sub(
        r"Site:Location,\s*[^;]+;",
        "",
        idf_content,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return cleaned


def inject_design_days(
    idf_path: Path,
    ddy_path: Path,
    heating_design_days: list[str],
    cooling_design_days: list[str],
    update_site_location: bool = True,
) -> None:
    """
    Inject selected design days from DDY file into IDF file.

    This function:
    1. Removes existing design days from the IDF
    2. Optionally updates Site:Location from DDY
    3. Injects the selected heating and cooling design days

    Args:
        idf_path: Path to the IDF file to modify (modified in place)
        ddy_path: Path to the DDY file to read design days from
        heating_design_days: List of heating design day condition types
        cooling_design_days: List of cooling design day condition types
        update_site_location: Whether to update Site:Location from DDY

    Raises:
        DDYInjectionError: If injection fails
    """
    try:
        # Read files
        idf_content = idf_path.read_text(encoding="utf-8", errors="ignore")
        ddy_content = ddy_path.read_text(encoding="utf-8", errors="ignore")

        # Remove existing design days
        idf_content = _remove_existing_design_days(idf_content)

        # Extract and inject Site:Location if requested
        if update_site_location:
            site_location = _extract_site_location(ddy_content)
            if site_location:
                idf_content = _remove_existing_site_location(idf_content)
                # Find a good insertion point (after Version object or at start)
                version_match = re.search(r"(Version,\s*[^;]+;)", idf_content, flags=re.IGNORECASE)
                if version_match:
                    insert_pos = version_match.end()
                    idf_content = (
                        idf_content[:insert_pos] + "\n\n" + site_location + idf_content[insert_pos:]
                    )
                else:
                    idf_content = site_location + "\n\n" + idf_content

        # Extract and inject design days
        all_design_days = heating_design_days + cooling_design_days
        design_day_blocks = _extract_design_day_blocks(ddy_content, all_design_days)

        if not design_day_blocks:
            logger.warning(
                "no_matching_design_days",
                ddy_path=str(ddy_path),
                requested=all_design_days,
            )
        else:
            # Find insertion point for design days (after Site:Location or at end of header)
            # Look for end of Site:Location or after Version
            site_loc_match = re.search(r"Site:Location,\s*[^;]+;", idf_content, flags=re.IGNORECASE)
            if site_loc_match:
                insert_pos = site_loc_match.end()
            else:
                version_match = re.search(r"Version,\s*[^;]+;", idf_content, flags=re.IGNORECASE)
                insert_pos = version_match.end() if version_match else 0

            # Build design days section
            design_days_section = "\n\n! ============= Design Days from DDY =============\n"
            design_days_section += "\n\n".join(design_day_blocks)
            design_days_section += "\n\n! ============= End Design Days =============\n"

            idf_content = idf_content[:insert_pos] + design_days_section + idf_content[insert_pos:]

        # Write modified IDF
        idf_path.write_text(idf_content, encoding="utf-8")

        logger.info(
            "design_days_injected",
            idf_path=str(idf_path),
            heating_count=len(heating_design_days),
            cooling_count=len(cooling_design_days),
            blocks_injected=len(design_day_blocks),
        )

    except OSError as e:
        logger.error("ddy_injection_failed", error=str(e), exc_info=True)
        raise DDYInjectionError(f"Failed to inject design days: {e}") from e


def get_default_design_days() -> DesignDaySelection:
    """
    Get the default design day selections.

    Returns:
        DesignDaySelection with default heating and cooling design days.
    """
    return DesignDaySelection()
