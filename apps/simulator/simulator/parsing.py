"""Parse EnergyPlus simulation results."""

import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd

from core.logging import get_logger

logger = get_logger(__name__)


def parse_results(output_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Parse EnergyPlus output files to extract metrics and zone results.

    Args:
        output_dir: Directory containing simulation outputs (eplusout.sql, etc.)

    Returns:
        Tuple of (overall_metrics, zone_results)
    """
    sql_path = output_dir / "eplusout.sql"

    if not sql_path.exists():
        logger.warning("sql_output_not_found", path=str(sql_path))
        return {}, []

    try:
        # Connect to SQLite database
        conn = sqlite3.connect(str(sql_path))

        # Extract overall metrics
        metrics = extract_overall_metrics(conn)

        # Extract zone-level results
        zones = extract_zone_results(conn)

        conn.close()

        logger.info("results_parsed", metrics_count=len(metrics), zones_count=len(zones))

        return metrics, zones

    except Exception as e:
        logger.error("parsing_failed", error=str(e), exc_info=True)
        return {}, []


def extract_overall_metrics(conn: sqlite3.Connection) -> dict[str, Any]:
    """Extract overall building metrics from SQL database."""
    try:
        # Query annual summaries
        query = """
        SELECT
            RowName,
            Value
        FROM
            TabularDataWithStrings
        WHERE
            ReportName = 'AnnualBuildingUtilityPerformanceSummary'
            AND TableName = 'Site and Source Energy'
        """

        df = pd.read_sql_query(query, conn)

        metrics = {}
        for _, row in df.iterrows():
            key = row["RowName"].lower().replace(" ", "_")
            metrics[key] = float(row["Value"]) if row["Value"] else 0.0

        return metrics

    except Exception as e:
        logger.error("metrics_extraction_failed", error=str(e))
        return {}


def extract_zone_results(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Extract zone-level thermal performance metrics."""
    try:
        # Query zone loads
        query = """
        SELECT
            ZoneName,
            RowName,
            Value
        FROM
            TabularDataWithStrings
        WHERE
            ReportName = 'HVACSizingSummary'
            AND TableName = 'Zone Sensible Cooling'
        """

        df = pd.read_sql_query(query, conn)

        # Group by zone
        zones = []
        for zone_name, group in df.groupby("ZoneName"):
            # Ensure zone_name is a string before lower()
            zone_name_str = zone_name if isinstance(zone_name, str) else str(zone_name)

            # Determine zone type (simplified heuristic)
            zone_type = "core" if "core" in zone_name_str.lower() else "perimeter"

            zone_data = {
                "zone_type": zone_type,
                "zone_name": zone_name_str,
                "peak_heat": 0.0,
                "peak_cool": 0.0,
                "eui": 0.0,
                "demand_bins": {},
            }

            # Extract metrics
            for _, row in group.iterrows():
                if "Cooling" in row["RowName"]:
                    zone_data["peak_cool"] = float(row["Value"]) if row["Value"] else 0.0
                elif "Heating" in row["RowName"]:
                    zone_data["peak_heat"] = float(row["Value"]) if row["Value"] else 0.0

            zones.append(zone_data)

        return zones

    except Exception as e:
        logger.error("zone_extraction_failed", error=str(e))
        return []
