#!/usr/bin/env python
"""
Reprocess existing simulation runs to calculate correct coincident peaks.

This script recalculates peak values for existing runs that were computed
using the old method (summing zone peaks instead of calculating coincident peaks).

Usage:
    uv run python scripts/reprocess_peaks.py [--dry-run] [--run-id RUN_ID]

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
from simulator.parsing import calculate_coincident_peaks

logger = get_logger(__name__)


def reprocess_run(session: Session, run_id: UUID, dry_run: bool = False) -> dict[str, int]:
    """
    Reprocess a single run to recalculate coincident peaks.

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

    logger.info("reprocessing_peaks", run_id=str(run_id), sql_path=str(sql_path))

    try:
        # Connect to SQL file
        conn = sqlite3.connect(sql_path.as_posix())

        # Get all zone results for this run
        zone_results = session.exec(select(ZoneResult).where(ZoneResult.run_id == run_id)).all()

        for zone_result in zone_results:
            run_period_name = zone_result.run_period_name
            zone_name = zone_result.zone_name if zone_result.zone_type != "building" else None

            # Calculate coincident peaks from timeseries
            try:
                coincident_heat, coincident_cool = calculate_coincident_peaks(
                    conn, run_period_name, zone_name
                )

                # Update zone result with new peak values
                # Note: Design peaks should already be populated from HVAC sizing or zone sums
                # We're only updating coincident peaks here from timeseries analysis
                if not dry_run:
                    zone_result.coincident_peak_heat_w = coincident_heat
                    zone_result.coincident_peak_cool_w = coincident_cool
                    session.add(zone_result)

                logger.info(
                    "zone_peaks_updated",
                    run_id=str(run_id),
                    zone=zone_result.zone_name,
                    zone_type=zone_result.zone_type,
                    coincident_heat_w=coincident_heat,
                    coincident_cool_w=coincident_cool,
                    dry_run=dry_run,
                )

                stats["updated"] += 1

            except Exception as e:
                logger.error(
                    "zone_peak_calculation_failed",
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
        description="Reprocess existing runs to calculate correct coincident peaks"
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
    print(f"Runs skipped (no SQL): {stats['skipped']}")
    print(f"Errors encountered: {stats['errors']}")
    print("=" * 60 + "\n")

    return 0 if stats["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
