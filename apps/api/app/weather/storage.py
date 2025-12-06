"""Weather file storage management."""

import hashlib
import shutil
from pathlib import Path
from typing import Any
from uuid import UUID

from core.config import get_settings
from core.logging import get_logger

logger = get_logger(__name__)


class StorageError(Exception):
    """Raised when storage operation fails."""

    pass


def get_weather_storage_path() -> Path:
    """Get base path for weather file storage."""
    settings = get_settings()
    base_path = Path(settings.artifacts_base_path).resolve() / "weather"
    base_path.mkdir(parents=True, exist_ok=True)
    return base_path


def compute_sha256(file_path: Path) -> str:
    """Compute SHA256 hash of file."""
    sha256_hash = hashlib.sha256()
    with file_path.open("rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


def store_seeded_weather_file(
    epw_path: Path,
    country: str,
    city: str,
    wmo_station: str | None = None,
    tmy_type: str | None = None,
    tmy_years: str | None = None,
    ddy_path: Path | None = None,
) -> tuple[Path, Path]:
    """
    Store seeded weather files (EPW and optionally DDY) in organized directory structure.

    Storage paths:
        - artifacts/weather/{country}/{city}/{wmo_station}_{tmy_type}.epw
        - artifacts/weather/{country}/{city}/{wmo_station}_{tmy_type}-{tmy_years}.epw (with years)
        - artifacts/weather/{country}/{city}/{wmo_station}_{tmy_type}.ddy (if provided)

    Args:
        epw_path: Source EPW file path
        country: Country name (used for directory)
        city: City name (used for directory)
        wmo_station: WMO station ID (used for filename)
        tmy_type: TMY dataset type (TMY3, TMYx, CWEC, etc.)
        tmy_years: Year range for TMYx datasets (2004-2018, etc.)
        ddy_path: Optional source DDY file path

    Returns:
        Path to stored EPW file
        Path to EPW file relative to artifacts base

    Raises:
        StorageError: If storage operation fails
    """
    try:
        base_path = get_weather_storage_path()

        # Create organized directory structure
        country_safe = sanitize_path_component(country)
        city_safe = sanitize_path_component(city)

        target_dir = base_path / country_safe / city_safe
        target_dir.mkdir(parents=True, exist_ok=True)

        # Generate base filename with TMY type to prevent conflicts
        base_filename = wmo_station if wmo_station else city_safe
        if tmy_type:
            tmy_suffix = tmy_type
            if tmy_years:
                tmy_suffix = f"{tmy_type}-{tmy_years}"
            base_filename = f"{base_filename}_{sanitize_path_component(tmy_suffix)}"

        # Store EPW file
        epw_target_path = target_dir / f"{base_filename}.epw"
        shutil.copy2(epw_path, epw_target_path)

        logger.info(
            "weather_file_stored",
            source=str(epw_path),
            target=str(epw_target_path),
            country=country,
            city=city,
        )

        # Store DDY file if provided
        if ddy_path and ddy_path.exists():
            ddy_target_path = target_dir / f"{base_filename}.ddy"
            shutil.copy2(ddy_path, ddy_target_path)
            logger.info(
                "ddy_file_stored",
                source=str(ddy_path),
                target=str(ddy_target_path),
            )

        return epw_target_path, epw_target_path.relative_to(
            get_settings().artifacts_base_path.resolve()
        )

    except OSError as e:
        logger.error("weather_file_storage_failed", error=str(e), source=str(epw_path))
        raise StorageError(f"Failed to store weather file: {e}") from e


def store_custom_weather_file(source_path: Path, weather_id: UUID) -> Path:
    """
    Store a custom uploaded weather file.

    Storage path: artifacts/weather/custom/{uuid}.epw

    Args:
        source_path: Source EPW file path
        weather_id: UUID for the weather file

    Returns:
        Path to stored file

    Raises:
        StorageError: If storage operation fails
    """
    try:
        base_path = get_weather_storage_path()
        custom_dir = base_path / "custom"
        custom_dir.mkdir(parents=True, exist_ok=True)

        target_path = custom_dir / f"{weather_id}.epw"

        # Copy file
        shutil.copy2(source_path, target_path)

        logger.info(
            "custom_weather_file_stored",
            source=str(source_path),
            target=str(target_path),
            weather_id=str(weather_id),
        )

        return target_path

    except OSError as e:
        logger.error("custom_weather_storage_failed", error=str(e), source=str(source_path))
        raise StorageError(f"Failed to store custom weather file: {e}") from e


def delete_weather_file(file_path: Path) -> None:
    """
    Delete weather file from storage.

    Args:
        file_path: Path to weather file

    Raises:
        StorageError: If deletion fails
    """
    try:
        if file_path.exists():
            file_path.unlink()
            logger.info("weather_file_deleted", path=str(file_path))
        else:
            logger.warning("weather_file_not_found", path=str(file_path))

    except OSError as e:
        logger.error("weather_file_deletion_failed", error=str(e), path=str(file_path))
        raise StorageError(f"Failed to delete weather file: {e}") from e


def sanitize_path_component(name: str) -> str:
    """
    Sanitize a string for use as a path component.

    Args:
        name: Original name

    Returns:
        Sanitized name safe for filesystem
    """
    # Replace spaces with underscores
    safe = name.replace(" ", "_")

    # Remove or replace problematic characters
    safe = "".join(c for c in safe if c.isalnum() or c in ("_", "-"))

    # Limit length
    if len(safe) > 100:
        safe = safe[:100]

    return safe


def get_ddy_path_for_epw(epw_path: Path) -> Path | None:
    """
    Get the DDY file path corresponding to an EPW file.

    DDY files are stored alongside EPW files with the same base name.

    Args:
        epw_path: Path to the EPW file

    Returns:
        Path to the DDY file if it exists, None otherwise
    """
    ddy_path = epw_path.with_suffix(".ddy")
    if ddy_path.exists():
        return ddy_path
    return None


def get_storage_stats() -> dict[str, Any]:
    """
    Get statistics about weather file storage.

    Returns:
        Dictionary with storage statistics
    """
    base_path = get_weather_storage_path()

    total_epw_files = sum(1 for _ in base_path.rglob("*.epw"))
    total_ddy_files = sum(1 for _ in base_path.rglob("*.ddy"))
    total_size = sum(f.stat().st_size for f in base_path.rglob("*.epw"))
    total_size += sum(f.stat().st_size for f in base_path.rglob("*.ddy"))

    return {
        "total_epw_files": total_epw_files,
        "total_ddy_files": total_ddy_files,
        "total_size_bytes": total_size,
        "total_size_mb": round(total_size / (1024 * 1024), 2),
        "storage_path": str(base_path),
    }
