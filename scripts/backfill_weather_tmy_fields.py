"""Backfill tmy_type and tmy_years from epw_metadata for existing weather records.

Usage:
    # Dry run to see what would be updated
    uv run python scripts/backfill_weather_tmy_fields.py --dry-run

    # Backfill all records
    uv run python scripts/backfill_weather_tmy_fields.py
"""

import argparse
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlmodel import select

from app.weather.parser import parse_tmy_components
from core.db import create_session_factory
from core.logging import configure_logging, get_logger
from core.models import WeatherFile

configure_logging()
logger = get_logger(__name__)
SessionLocal = create_session_factory()


def backfill_weather_tmy_fields(dry_run: bool = True) -> None:
    """
    Backfill tmy_type and tmy_years from epw_metadata.data_source.

    Args:
        dry_run: If True, only show what would be updated without making changes.
    """
    with SessionLocal() as session:
        weather_files = session.exec(select(WeatherFile)).all()

        updated_count = 0
        skipped_count = 0

        for wf in weather_files:
            raw_data_source = wf.epw_metadata.get("data_source") if wf.epw_metadata else None

            if not raw_data_source:
                logger.warning(
                    "no_data_source",
                    weather_id=str(wf.id),
                    location=wf.location_name,
                )
                skipped_count += 1
                continue

            tmy_type, tmy_years = parse_tmy_components(raw_data_source)

            # Skip if already populated with same values
            if wf.tmy_type == tmy_type and wf.tmy_years == tmy_years:
                skipped_count += 1
                continue

            if dry_run:
                print(
                    f"Would update {wf.id} ({wf.location_name}): "
                    f"tmy_type='{tmy_type}', tmy_years='{tmy_years}' "
                    f"(from: '{raw_data_source}')"
                )
            else:
                wf.tmy_type = tmy_type
                wf.tmy_years = tmy_years
                logger.info(
                    "weather_tmy_updated",
                    weather_id=str(wf.id),
                    location=wf.location_name,
                    tmy_type=tmy_type,
                    tmy_years=tmy_years,
                )

            updated_count += 1

        if not dry_run:
            session.commit()
            print("\n✅ Backfill completed!")
        else:
            print("\n🔍 Dry run completed (no changes made)")

        print(f"   Updated: {updated_count}")
        print(f"   Skipped: {skipped_count}")
        print(f"   Total:   {len(weather_files)}")


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Backfill tmy_type and tmy_years fields for existing weather records."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be updated without making changes",
    )
    args = parser.parse_args()

    backfill_weather_tmy_fields(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
