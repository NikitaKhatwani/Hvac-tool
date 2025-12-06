"""Rename existing weather files to include TMY type in filename.

This script renames weather files from the old format (e.g., 725300.epw)
to the new format that includes TMY type (e.g., 725300_TMY3.epw).

Usage:
    # Dry run to see what would be renamed
    uv run python scripts/rename_weather_files.py --dry-run

    # Rename all files
    uv run python scripts/rename_weather_files.py
"""

import argparse
import shutil
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlmodel import select

from app.weather.storage import sanitize_path_component
from core.config import get_settings
from core.db import create_session_factory
from core.logging import configure_logging, get_logger
from core.models import WeatherFile

configure_logging()
logger = get_logger(__name__)
SessionLocal = create_session_factory()


def generate_new_filename(
    wmo_station: str | None,
    city: str,
    tmy_type: str | None,
    tmy_years: str | None,
) -> str:
    """Generate the new filename format with TMY type included."""
    base = wmo_station if wmo_station else sanitize_path_component(city)
    if tmy_type:
        tmy_suffix = tmy_type
        if tmy_years:
            tmy_suffix = f"{tmy_type}-{tmy_years}"
        base = f"{base}_{sanitize_path_component(tmy_suffix)}"
    return base


def rename_weather_files(dry_run: bool = True) -> None:
    """
    Rename existing weather files to include TMY type in filename.

    Args:
        dry_run: If True, only show what would be renamed without making changes.
    """
    settings = get_settings()

    with SessionLocal() as session:
        weather_files = session.exec(select(WeatherFile)).all()

        renamed_count = 0
        skipped_count = 0
        missing_count = 0
        error_count = 0

        for wf in weather_files:
            # Skip if no TMY type (can't determine new filename)
            if not wf.tmy_type:
                logger.warning(
                    "no_tmy_type",
                    weather_id=str(wf.id),
                    location=wf.location_name,
                )
                skipped_count += 1
                continue

            current_path = settings.artifacts_base_path / wf.file_path
            if not current_path.exists():
                logger.warning(
                    "file_missing",
                    weather_id=str(wf.id),
                    path=str(current_path),
                )
                missing_count += 1
                continue

            # Generate new filename
            new_filename = generate_new_filename(
                wmo_station=wf.wmo_station,
                city=wf.city,
                tmy_type=wf.tmy_type,
                tmy_years=wf.tmy_years,
            )
            new_path = current_path.parent / f"{new_filename}.epw"

            # Skip if already correct
            if current_path == new_path:
                skipped_count += 1
                continue

            # Check if target already exists (conflict)
            if new_path.exists() and new_path != current_path:
                logger.error(
                    "target_exists",
                    weather_id=str(wf.id),
                    current=str(current_path),
                    target=str(new_path),
                )
                error_count += 1
                continue

            if dry_run:
                print(f"Would rename: {current_path.name} -> {new_path.name}")
                print(f"  Full path: {current_path} -> {new_path}")
            else:
                try:
                    # Rename EPW file
                    shutil.move(str(current_path), str(new_path))

                    # Also rename DDY if it exists
                    current_ddy = current_path.with_suffix(".ddy")
                    if current_ddy.exists():
                        new_ddy = new_path.with_suffix(".ddy")
                        shutil.move(str(current_ddy), str(new_ddy))
                        logger.info(
                            "ddy_file_renamed",
                            old_path=str(current_ddy),
                            new_path=str(new_ddy),
                        )

                    # Update database record
                    new_relative_path = new_path.relative_to(settings.artifacts_base_path)
                    wf.file_path = new_relative_path.as_posix()

                    logger.info(
                        "weather_file_renamed",
                        weather_id=str(wf.id),
                        old_path=str(current_path),
                        new_path=str(new_path),
                    )

                except OSError as e:
                    logger.error(
                        "rename_failed",
                        weather_id=str(wf.id),
                        error=str(e),
                    )
                    error_count += 1
                    continue

            renamed_count += 1

        if not dry_run:
            session.commit()
            print("\n✅ Rename completed!")
        else:
            print("\n🔍 Dry run completed (no changes made)")

        print(f"   Renamed:  {renamed_count}")
        print(f"   Skipped:  {skipped_count}")
        print(f"   Missing:  {missing_count}")
        print(f"   Errors:   {error_count}")
        print(f"   Total:    {len(weather_files)}")


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Rename existing weather files to include TMY type in filename."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be renamed without making changes",
    )
    args = parser.parse_args()

    rename_weather_files(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
