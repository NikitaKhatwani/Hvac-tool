"""Parse EnergyPlus SQL output for timeseries data.

This module provides utilities for extracting timeseries data from EnergyPlus
SQL output files. It is used by both the API (for serving timeseries endpoints)
and the simulator (for post-processing results).
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Any

import pandas as pd

from core.logging import get_logger

if TYPE_CHECKING:
    from pathlib import Path

logger = get_logger(__name__)


def parse_timeseries_from_sql(sql_path: Path, run_period_name: str | None = None) -> dict[str, Any]:
    """
    Parse timeseries data from EnergyPlus SQL output.

    Extracts hourly energy consumption, zone temperatures, and heating/cooling loads.

    Args:
        sql_path: Path to eplusout.sql file
        run_period_name: Optional RunPeriod name to filter by (defaults to first available)

    Returns:
        Dictionary with timeseries arrays for energy, temperatures, and loads
    """
    if not sql_path.exists():
        logger.warning("sql_file_not_found", path=sql_path.as_posix())
        return {}

    try:
        conn = sqlite3.connect(sql_path.as_posix())

        # Get available RunPeriods (Weather Run Periods only)
        run_periods_query = """
        SELECT EnvironmentPeriodIndex, EnvironmentName
        FROM EnvironmentPeriods
        WHERE EnvironmentType = 3
        ORDER BY EnvironmentPeriodIndex
        """
        run_periods_df = pd.read_sql_query(run_periods_query, conn)

        if run_periods_df.empty:
            logger.warning("no_run_periods_found", path=sql_path.as_posix())
            conn.close()
            return {}

        # Determine which RunPeriod to use
        if run_period_name:
            # Use specified RunPeriod
            period_row = run_periods_df[run_periods_df["EnvironmentName"] == run_period_name]
            if period_row.empty:
                logger.warning(
                    "run_period_not_found",
                    requested=run_period_name,
                    available=run_periods_df["EnvironmentName"].tolist(),
                )
                # Fall back to first period
                env_period_idx = int(run_periods_df["EnvironmentPeriodIndex"].iloc[0])
                actual_period_name = str(run_periods_df["EnvironmentName"].iloc[0])
            else:
                env_period_idx = int(period_row["EnvironmentPeriodIndex"].iloc[0])
                actual_period_name = run_period_name
        else:
            # Use first available RunPeriod
            env_period_idx = int(run_periods_df["EnvironmentPeriodIndex"].iloc[0])
            actual_period_name = str(run_periods_df["EnvironmentName"].iloc[0])

        logger.info(
            "timeseries_using_run_period",
            period_name=actual_period_name,
            period_index=env_period_idx,
        )

        # Query variable metadata (EnergyPlus uses 'Name' not 'VariableName')
        dict_query = """
        SELECT
            ReportDataDictionaryIndex,
            Name,
            KeyValue,
            ReportingFrequency
        FROM
            ReportDataDictionary
        WHERE
            ReportingFrequency = 'Hourly'
        """

        dict_df = pd.read_sql_query(dict_query, conn)

        # Filter for variables of interest
        # Look for facility-level energy meters by fuel type (Name ends with :Facility)
        # These are from Output:Meter objects like "Electricity:Facility"
        facility_energy_meters = dict_df[dict_df["Name"].str.endswith(":Facility", na=False)]
        temp_vars = dict_df[
            dict_df["Name"].str.contains("Zone Mean Air Temperature", case=False, na=False)
        ]
        # Search for heating variables (support both Ideal Loads and Air System)
        heat_vars = dict_df[
            dict_df["Name"].str.contains(
                "Zone Ideal Loads Zone Total Heating|Zone Air System Sensible Heating",
                case=False,
                na=False,
            )
        ]
        # Search for cooling variables (support both Ideal Loads and Air System)
        cool_vars = dict_df[
            dict_df["Name"].str.contains(
                "Zone Ideal Loads Zone Total Cooling|Zone Air System Sensible Cooling",
                case=False,
                na=False,
            )
        ]

        timeseries_data: dict[str, Any] = {
            "timestamps": [],
            "energy_by_fuel": {},  # Dict of fuel_type -> values (e.g., "Electricity" -> [...])
            "zone_temperatures": {},
            "heating_loads": {},
            "cooling_loads": {},
        }

        # Extract facility energy consumption by fuel type
        for _, var in facility_energy_meters.iterrows():
            meter_name = str(var["Name"])  # e.g., "Electricity:Facility"
            fuel_type = meter_name.split(":")[0]  # Extract fuel type (e.g., "Electricity")
            var_idx = int(var["ReportDataDictionaryIndex"])

            # Join with Time table to get proper timestamps (parameterized)
            energy_query = """
            SELECT
                t.Month || '-' || t.Day || ' ' || t.Hour || ':00' as Timestamp,
                rd.Value
            FROM
                ReportData rd
            JOIN
                Time t ON rd.TimeIndex = t.TimeIndex
            WHERE
                rd.ReportDataDictionaryIndex = ?
                AND t.EnvironmentPeriodIndex = ?
                AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)
            ORDER BY
                rd.TimeIndex
            """
            energy_df = pd.read_sql_query(energy_query, conn, params=(var_idx, env_period_idx))

            # Use first fuel type's timestamps as the master timestamp list
            if not timeseries_data["timestamps"] and not energy_df.empty:
                timeseries_data["timestamps"] = energy_df["Timestamp"].tolist()

            # Convert J to kWh (EnergyPlus reports in Joules)
            values_kwh = [v / 3_600_000 for v in energy_df["Value"].tolist()]
            timeseries_data["energy_by_fuel"][fuel_type] = values_kwh

        # Extract zone temperatures (parameterized)
        for _, var in temp_vars.iterrows():
            zone_name = str(var["KeyValue"])
            var_idx = int(var["ReportDataDictionaryIndex"])
            temp_query = """
            SELECT
                rd.Value
            FROM
                ReportData rd
            JOIN
                Time t ON rd.TimeIndex = t.TimeIndex
            WHERE
                rd.ReportDataDictionaryIndex = ?
                AND t.EnvironmentPeriodIndex = ?
                AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)
            ORDER BY
                rd.TimeIndex
            """
            temp_df = pd.read_sql_query(temp_query, conn, params=(var_idx, env_period_idx))
            timeseries_data["zone_temperatures"][zone_name] = temp_df["Value"].tolist()

        # Extract heating loads (parameterized)
        for _, var in heat_vars.iterrows():
            zone_name = str(var["KeyValue"])
            var_idx = int(var["ReportDataDictionaryIndex"])
            heat_query = """
            SELECT
                rd.Value
            FROM
                ReportData rd
            JOIN
                Time t ON rd.TimeIndex = t.TimeIndex
            WHERE
                rd.ReportDataDictionaryIndex = ?
                AND t.EnvironmentPeriodIndex = ?
                AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)
            ORDER BY
                rd.TimeIndex
            """
            heat_df = pd.read_sql_query(heat_query, conn, params=(var_idx, env_period_idx))
            timeseries_data["heating_loads"][zone_name] = heat_df["Value"].tolist()

        # Extract cooling loads (parameterized)
        for _, var in cool_vars.iterrows():
            zone_name = str(var["KeyValue"])
            var_idx = int(var["ReportDataDictionaryIndex"])
            cool_query = """
            SELECT
                rd.Value
            FROM
                ReportData rd
            JOIN
                Time t ON rd.TimeIndex = t.TimeIndex
            WHERE
                rd.ReportDataDictionaryIndex = ?
                AND t.EnvironmentPeriodIndex = ?
                AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)
            ORDER BY
                rd.TimeIndex
            """
            cool_df = pd.read_sql_query(cool_query, conn, params=(var_idx, env_period_idx))
            timeseries_data["cooling_loads"][zone_name] = cool_df["Value"].tolist()

        conn.close()

        logger.info(
            "timeseries_parsed",
            fuel_types=list(timeseries_data["energy_by_fuel"].keys()),
            zones=len(timeseries_data["zone_temperatures"]),
        )

        return timeseries_data

    except Exception as e:
        logger.error("timeseries_parsing_failed", error=str(e), exc_info=True)
        return {}
