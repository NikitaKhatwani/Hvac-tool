#!/usr/bin/env python
"""
Reprocess existing simulation runs to fix EUI calculation.

The original EUI query only captured electricity EUI, missing district heating/cooling.
This script recalculates EUI from the correct 'Site and Source Energy' table.

Usage:
    uv run python scripts/reprocess_eui.py [--dry-run] [--run-id RUN_ID]

Options:
    --dry-run         Show what would be updated without making changes
    --run-id RUN_ID   Process only a specific run ID (default: all runs)
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

import pandas as pd
from sqlalchemy.orm.attributes import flag_modified
from sqlmodel import Session, select

from core.config import get_settings
from core.db import get_engine
from core.logging import get_logger
from core.models import Run

logger = get_logger(__name__)


def get_correct_eui_from_sql(sql_path: Path) -> dict[str, float]:
    """
    Extract correct EUI values from EnergyPlus SQL output.

    Uses the 'Site and Source Energy' table which includes all fuel types,
    not 'Utility Use Per Total Floor Area' which only returns electricity.

    Args:
        sql_path: Path to EnergyPlus SQL output file

    Returns:
        Dictionary with run_period -> EUI (kWh/m²/yr) mapping
    """
    conn = sqlite3.connect(sql_path.as_posix())

    eui_by_period: dict[str, float] = {}

    try:
        # Get EUI from Site and Source Energy table (correct total including all fuels)
        eui_query = """
        SELECT Value
        FROM TabularDataWithStrings
        WHERE ReportName = 'AnnualBuildingUtilityPerformanceSummary'
            AND TableName = 'Site and Source Energy'
            AND RowName = 'Total Site Energy'
            AND ColumnName = 'Energy Per Total Building Area'
        LIMIT 1
        """
        eui_result = pd.read_sql_query(eui_query, conn)

        if not eui_result.empty:
            eui_mj = float(eui_result["Value"].iloc[0])
            # Convert MJ/m² to kWh/m²/yr (1 kWh = 3.6 MJ)
            eui_kwh = eui_mj / 3.6

            # Get run periods
            periods_query = """
            SELECT DISTINCT EnvironmentName
            FROM EnvironmentPeriods
            WHERE EnvironmentType = 3
            """
            periods_result = pd.read_sql_query(periods_query, conn)

            if not periods_result.empty:
                for _, row in periods_result.iterrows():
                    period_name = str(row["EnvironmentName"]).upper()
                    eui_by_period[period_name] = eui_kwh
            else:
                # Fallback to default period name
                eui_by_period["RUN PERIOD 1"] = eui_kwh

    finally:
        conn.close()

    return eui_by_period


def reprocess_run_eui(session: Session, run_id: UUID, dry_run: bool = False) -> dict[str, Any]:
    """
    Reprocess a single run to recalculate EUI.

    Args:
        session: Database session
        run_id: Run ID to process
        dry_run: If True, don't commit changes

    Returns:
        Dictionary with update status
    """
    result: dict[str, Any] = {"status": "skipped", "old_eui": None, "new_eui": None}

    # Get run
    run = session.get(Run, run_id)
    if not run:
        logger.warning("run_not_found", run_id=str(run_id))
        result["status"] = "error"
        result["error"] = "Run not found"
        return result

    if run.status != "completed":
        logger.debug("skipping_non_completed_run", run_id=str(run_id), status=run.status)
        result["status"] = "skipped"
        result["reason"] = f"Run status is {run.status}"
        return result

    # Find SQL artifact
    sql_artifact = None
    for artifact in run.artifacts:
        if artifact.kind == "sql" and artifact.path.endswith(".sql"):
            sql_artifact = artifact
            break

    if not sql_artifact:
        logger.warning("no_sql_artifact", run_id=str(run_id))
        result["status"] = "skipped"
        result["reason"] = "No SQL artifact"
        return result

    # Check if SQL file exists
    settings = get_settings()
    sql_path = Path(settings.artifacts_base_path) / sql_artifact.path
    if not sql_path.exists():
        logger.warning("sql_file_not_found", run_id=str(run_id), path=str(sql_path))
        result["status"] = "skipped"
        result["reason"] = "SQL file not found"
        return result

    try:
        # Get correct EUI from SQL
        eui_by_period = get_correct_eui_from_sql(sql_path)

        if not eui_by_period:
            logger.warning("no_eui_found", run_id=str(run_id))
            result["status"] = "skipped"
            result["reason"] = "No EUI data in SQL"
            return result

        # Update metrics in run
        metrics = run.metrics or {}
        updated = False

        for period_name, new_eui in eui_by_period.items():
            if period_name in metrics:
                old_eui = metrics[period_name].get("total_eui_kwh_m2_yr")
                result["old_eui"] = old_eui
                result["new_eui"] = new_eui

                if old_eui != new_eui:
                    metrics[period_name]["total_eui_kwh_m2_yr"] = new_eui
                    updated = True

                    logger.info(
                        "eui_updated",
                        run_id=str(run_id),
                        period=period_name,
                        old_eui=old_eui,
                        new_eui=new_eui,
                        dry_run=dry_run,
                    )

        if updated:
            if not dry_run:
                run.metrics = metrics
                # Flag the JSON field as modified so SQLAlchemy detects the change
                flag_modified(run, "metrics")
                session.add(run)
                session.commit()
            result["status"] = "updated"
        else:
            result["status"] = "unchanged"

    except Exception as e:
        logger.error("eui_reprocessing_failed", run_id=str(run_id), error=str(e), exc_info=True)
        result["status"] = "error"
        result["error"] = str(e)
        if not dry_run:
            session.rollback()

    return result


def main() -> int:
    """Main entry point for EUI reprocessing script."""
    parser = argparse.ArgumentParser(
        description="Reprocess existing runs to fix EUI calculation (electricity-only -> all fuels)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be updated without making changes",
    )
    parser.add_argument(
        "--run-id",
        type=str,
        help="Process only a specific run ID (default: all completed runs)",
    )

    args = parser.parse_args()

    engine = get_engine()
    stats = {"updated": 0, "unchanged": 0, "skipped": 0, "error": 0}

    with Session(engine) as session:
        if args.run_id:
            # Process single run
            try:
                run_id = UUID(args.run_id)
                logger.info("reprocessing_single_run", run_id=args.run_id, dry_run=args.dry_run)
                result = reprocess_run_eui(session, run_id, dry_run=args.dry_run)
                stats[result["status"]] = 1

                if result["status"] == "updated":
                    print(f"Run {args.run_id}:")
                    print(f"  Old EUI: {result['old_eui']:.2f} kWh/m²/yr")
                    print(f"  New EUI: {result['new_eui']:.2f} kWh/m²/yr")

            except ValueError:
                logger.error("invalid_run_id", run_id=args.run_id)
                return 1
        else:
            # Process all completed runs
            runs = session.exec(select(Run).where(Run.status == "completed")).all()
            logger.info("reprocessing_all_runs", total_runs=len(runs), dry_run=args.dry_run)

            for run in runs:
                result = reprocess_run_eui(session, run.id, dry_run=args.dry_run)
                stats[result["status"]] += 1

            logger.info("reprocessing_complete", **stats, dry_run=args.dry_run)

    # Print summary
    print("\n" + "=" * 60)
    if args.dry_run:
        print("DRY RUN - No changes were made")
    print(f"Runs updated:   {stats['updated']}")
    print(f"Runs unchanged: {stats['unchanged']}")
    print(f"Runs skipped:   {stats['skipped']}")
    print(f"Errors:         {stats['error']}")
    print("=" * 60 + "\n")

    return 0 if stats["error"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
