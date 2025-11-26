#!/usr/bin/env python
"""
Reprocess existing simulation runs to recalculate temperature bins.

This script recalculates demand_bins for existing runs to use the new 5°F
temperature bin format required for EoL Calculator compatibility.

Old format: 9°F bins starting at 32°F (e.g., "32_to_41F")
New format: 5°F bins from -15°F to 115°F (e.g., "[-15,-10)")

Usage:
    uv run python scripts/reprocess_demand_bins.py [--dry-run] [--run-id RUN_ID]

Options:
    --dry-run         Show what would be updated without making changes
    --run-id RUN_ID   Process only a specific run ID (default: all runs)
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from uuid import UUID

from sqlmodel import Session, select

from core.config import get_settings
from core.db import get_engine
from core.logging import get_logger
from core.models import Run, ZoneResult
from simulator.parsing import calculate_temperature_bins

logger = get_logger(__name__)


def reprocess_run(session: Session, run_id: UUID, dry_run: bool = False) -> dict[str, int]:
    """
    Reprocess a single run to recalculate temperature bins.

    Args:
        session: Database session
        run_id: Run ID to process
        dry_run: If True, don't commit changes

    Returns:
        Dictionary with counts of updated zone results
    """
    stats = {"updated": 0, "skipped": 0, "errors": 0}

    # Get run
    run = session.get(Run, run_id)
    if not run:
        logger.warning("run_not_found", run_id=str(run_id))
        stats["errors"] += 1
        return stats

    logger.info("processing_run", run_id=str(run_id), status=run.status)

    # Find SQL artifact
    sql_artifact = None
    for artifact in run.artifacts:
        if artifact.kind == "sql" and artifact.path.endswith(".sql"):
            sql_artifact = artifact
            break

    if not sql_artifact:
        logger.warning("no_sql_artifact", run_id=str(run_id))
        stats["skipped"] += 1
        return stats

    # Check if SQL file exists
    settings = get_settings()
    sql_path = Path(settings.artifacts_base_path) / sql_artifact.path
    if not sql_path.exists():
        logger.warning("sql_file_not_found", run_id=str(run_id), path=str(sql_path))
        stats["skipped"] += 1
        return stats

    logger.info("reprocessing_demand_bins", run_id=str(run_id), sql_path=str(sql_path))

    try:
        # Connect to SQL file
        conn = sqlite3.connect(sql_path.as_posix())

        # Get all zone results for this run
        zone_results = session.exec(select(ZoneResult).where(ZoneResult.run_id == run_id)).all()

        for zone_result in zone_results:
            run_period_name = zone_result.run_period_name
            zone_name = zone_result.zone_name if zone_result.zone_type != "building" else None

            # Recalculate temperature bins with new format
            try:
                new_demand_bins = calculate_temperature_bins(conn, run_period_name, zone_name)

                # Check if new format differs from old (new format has space after comma)
                old_bins = zone_result.demand_bins or {}
                has_new_format = any(", " in key for key in old_bins.get("fahrenheit", {}))

                if has_new_format:
                    logger.info(
                        "zone_already_updated",
                        run_id=str(run_id),
                        zone=zone_result.zone_name,
                    )
                    stats["skipped"] += 1
                    continue

                # Update zone result with new bins
                if not dry_run:
                    zone_result.demand_bins = new_demand_bins
                    session.add(zone_result)

                # Count bins for logging
                f_bins = len(new_demand_bins.get("fahrenheit", {}))
                has_vent = bool(new_demand_bins.get("ventilation_heating"))

                logger.info(
                    "zone_bins_updated",
                    run_id=str(run_id),
                    zone=zone_result.zone_name,
                    zone_type=zone_result.zone_type,
                    fahrenheit_bins=f_bins,
                    has_ventilation=has_vent,
                    dry_run=dry_run,
                )

                stats["updated"] += 1

            except Exception as e:
                logger.error(
                    "zone_bins_calculation_failed",
                    run_id=str(run_id),
                    zone=zone_result.zone_name,
                    error=str(e),
                )
                stats["errors"] += 1

        conn.close()

        if not dry_run:
            session.commit()
            logger.info("run_reprocessed", run_id=str(run_id), **stats)

    except Exception as e:
        logger.error("run_reprocessing_failed", run_id=str(run_id), error=str(e), exc_info=True)
        stats["errors"] += 1
        if not dry_run:
            session.rollback()

    return stats


def main() -> int:
    """Main entry point for reprocessing script."""
    parser = argparse.ArgumentParser(
        description="Reprocess existing runs to recalculate temperature bins with new format"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be updated without making changes",
    )
    parser.add_argument(
        "--run-id",
        type=str,
        help="Process only a specific run ID (default: all runs)",
    )

    args = parser.parse_args()

    engine = get_engine()

    with Session(engine) as session:
        if args.run_id:
            # Process single run
            try:
                run_id = UUID(args.run_id)
                logger.info("reprocessing_single_run", run_id=args.run_id, dry_run=args.dry_run)
                stats = reprocess_run(session, run_id, dry_run=args.dry_run)
            except ValueError:
                logger.error("invalid_run_id", run_id=args.run_id)
                return 1
        else:
            # Process all runs
            runs = session.exec(select(Run)).all()
            logger.info("reprocessing_all_runs", total_runs=len(runs), dry_run=args.dry_run)

            total_stats = {"updated": 0, "skipped": 0, "errors": 0}
            for run in runs:
                run_stats = reprocess_run(session, run.id, dry_run=args.dry_run)
                for key in total_stats:
                    total_stats[key] += run_stats[key]

            logger.info("reprocessing_complete", **total_stats, dry_run=args.dry_run)
            stats = total_stats

    # Print summary
    print("\n" + "=" * 60)
    if args.dry_run:
        print("DRY RUN - No changes were made")
    print(f"Zone results updated: {stats['updated']}")
    print(f"Zones skipped (already updated or no SQL): {stats['skipped']}")
    print(f"Errors encountered: {stats['errors']}")
    print("=" * 60 + "\n")

    return 0 if stats["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
