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
        metrics: dict[str, Any] = {}

        # Query 1: Get building floor area (m²)
        area_query = """
        SELECT Value
        FROM TabularDataWithStrings
        WHERE ReportName = 'AnnualBuildingUtilityPerformanceSummary'
            AND TableName = 'Building Area'
            AND RowName = 'Total Building Area'
        LIMIT 1
        """
        area_result = pd.read_sql_query(area_query, conn)
        if not area_result.empty:
            metrics["floor_area_m2"] = float(area_result["Value"].iloc[0])
        else:
            metrics["floor_area_m2"] = 0.0

        # Query 2: Get total site energy (GJ) and convert to kWh/yr
        energy_query = """
        SELECT Value, Units
        FROM TabularDataWithStrings
        WHERE ReportName = 'AnnualBuildingUtilityPerformanceSummary'
            AND TableName = 'Site and Source Energy'
            AND RowName = 'Total Site Energy'
        LIMIT 1
        """
        energy_result = pd.read_sql_query(energy_query, conn)
        if not energy_result.empty:
            energy_gj = float(energy_result["Value"].iloc[0])
            # Convert GJ to kWh (1 GJ = 277.778 kWh)
            metrics["total_site_energy_kwh_yr"] = energy_gj * 277.778
        else:
            metrics["total_site_energy_kwh_yr"] = 0.0

        # Query 3: Get EUI (MJ/m²) and convert to kWh/m²/yr
        eui_query = """
        SELECT Value
        FROM TabularDataWithStrings
        WHERE ReportName = 'AnnualBuildingUtilityPerformanceSummary'
            AND TableName = 'Utility Use Per Total Floor Area'
            AND RowName = 'Total'
        LIMIT 1
        """
        eui_result = pd.read_sql_query(eui_query, conn)
        if not eui_result.empty:
            eui_mj = float(eui_result["Value"].iloc[0])
            # Convert MJ/m² to kWh/m²/yr (1 kWh = 3.6 MJ)
            metrics["total_eui_kwh_m2_yr"] = eui_mj / 3.6
        else:
            metrics["total_eui_kwh_m2_yr"] = 0.0

        logger.info("metrics_extracted", **metrics)
        return metrics

    except Exception as e:
        logger.error("metrics_extraction_failed", error=str(e), exc_info=True)
        return {}


def extract_zone_results(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Extract zone-level thermal performance metrics."""
    try:
        # Query zone cooling loads (correct column names: RowName=zone, ColumnName=metric)
        cooling_query = """
        SELECT
            RowName AS ZoneName,
            ColumnName,
            Value
        FROM
            TabularDataWithStrings
        WHERE
            ReportName = 'HVACSizingSummary'
            AND TableName = 'Zone Sensible Cooling'
            AND ColumnName IN ('Calculated Design Load', 'User Design Load')
        """

        # Query zone heating loads
        heating_query = """
        SELECT
            RowName AS ZoneName,
            ColumnName,
            Value
        FROM
            TabularDataWithStrings
        WHERE
            ReportName = 'HVACSizingSummary'
            AND TableName = 'Zone Sensible Heating'
            AND ColumnName IN ('Calculated Design Load', 'User Design Load')
        """

        cooling_df = pd.read_sql_query(cooling_query, conn)
        heating_df = pd.read_sql_query(heating_query, conn)

        # Get unique zone names from both dataframes
        all_zones = set(cooling_df["ZoneName"].unique()) | set(heating_df["ZoneName"].unique())

        zones = []
        for zone_name in all_zones:
            # Ensure zone_name is a string
            zone_name_str = zone_name if isinstance(zone_name, str) else str(zone_name)

            # Determine zone type (simplified heuristic)
            zone_type = "core" if "core" in zone_name_str.lower() else "perimeter"

            zone_data = {
                "zone_type": zone_type,
                "zone_name": zone_name_str,
                "peak_heat_w": 0.0,
                "peak_cool_w": 0.0,
                "eui_kwh_per_m2_per_year": 0.0,
                "demand_bins": {},
            }

            # Extract cooling load (prefer User Design Load, fallback to Calculated)
            zone_cooling = cooling_df[cooling_df["ZoneName"] == zone_name]
            if not zone_cooling.empty:
                user_load = zone_cooling[zone_cooling["ColumnName"] == "User Design Load"]
                if not user_load.empty:
                    zone_data["peak_cool_w"] = float(user_load["Value"].iloc[0])
                else:
                    calc_load = zone_cooling[zone_cooling["ColumnName"] == "Calculated Design Load"]
                    if not calc_load.empty:
                        zone_data["peak_cool_w"] = float(calc_load["Value"].iloc[0])

            # Extract heating load (prefer User Design Load, fallback to Calculated)
            zone_heating = heating_df[heating_df["ZoneName"] == zone_name]
            if not zone_heating.empty:
                user_load = zone_heating[zone_heating["ColumnName"] == "User Design Load"]
                if not user_load.empty:
                    zone_data["peak_heat_w"] = float(user_load["Value"].iloc[0])
                else:
                    calc_load = zone_heating[zone_heating["ColumnName"] == "Calculated Design Load"]
                    if not calc_load.empty:
                        zone_data["peak_heat_w"] = float(calc_load["Value"].iloc[0])

            zones.append(zone_data)

        logger.info("zone_results_extracted", zone_count=len(zones))
        return zones

    except Exception as e:
        logger.error("zone_extraction_failed", error=str(e), exc_info=True)
        return []


def parse_timeseries_from_sql(sql_path: Path) -> dict[str, Any]:
    """
    Parse timeseries data from EnergyPlus SQL output.

    Extracts hourly energy consumption, zone temperatures, and heating/cooling loads.

    Args:
        sql_path: Path to eplusout.sql file

    Returns:
        Dictionary with timeseries arrays for energy, temperatures, and loads
    """
    if not sql_path.exists():
        logger.warning("sql_file_not_found", path=str(sql_path))
        return {}

    try:
        conn = sqlite3.connect(str(sql_path))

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
        """  # TODO: refine to choose specific runperiods

        dict_df = pd.read_sql_query(dict_query, conn)

        # Filter for variables of interest
        energy_vars = dict_df[dict_df["Name"].str.contains("Electricity", case=False, na=False)]
        temp_vars = dict_df[
            dict_df["Name"].str.contains("Zone Mean Air Temperature", case=False, na=False)
        ]
        heat_vars = dict_df[
            dict_df["Name"].str.contains(
                "Zone Ideal Loads Zone Total Heating", case=False, na=False
            )
        ]
        cool_vars = dict_df[
            dict_df["Name"].str.contains(
                "Zone Ideal Loads Zone Total Cooling", case=False, na=False
            )
        ]

        timeseries_data: dict[str, Any] = {
            "timestamps": [],
            "energy_consumption": [],
            "zone_temperatures": {},
            "heating_loads": {},
            "cooling_loads": {},
        }

        # Extract energy consumption timeseries
        if not energy_vars.empty:
            energy_idx = energy_vars["ReportDataDictionaryIndex"].iloc[0]
            # Join with Time table to get proper timestamps
            energy_query = f"""
            SELECT
                t.Month || '-' || t.Day || ' ' || t.Hour || ':00' as Timestamp,
                rd.Value
            FROM
                ReportData rd
            JOIN
                Time t ON rd.TimeIndex = t.TimeIndex
            WHERE
                rd.ReportDataDictionaryIndex = {energy_idx}
                AND t.WarmupFlag = 0
            ORDER BY
                rd.TimeIndex
            """
            energy_df = pd.read_sql_query(energy_query, conn)
            timeseries_data["timestamps"] = energy_df["Timestamp"].tolist()
            timeseries_data["energy_consumption"] = energy_df["Value"].tolist()

        # Extract zone temperatures
        for _, var in temp_vars.iterrows():
            zone_name = var["KeyValue"]
            var_idx = var["ReportDataDictionaryIndex"]
            temp_query = f"""
            SELECT
                rd.Value
            FROM
                ReportData rd
            JOIN
                Time t ON rd.TimeIndex = t.TimeIndex
            WHERE
                rd.ReportDataDictionaryIndex = {var_idx}
                AND t.WarmupFlag = 0
            ORDER BY
                rd.TimeIndex
            """
            temp_df = pd.read_sql_query(temp_query, conn)
            timeseries_data["zone_temperatures"][zone_name] = temp_df["Value"].tolist()

        # Extract heating loads
        for _, var in heat_vars.iterrows():
            zone_name = var["KeyValue"]
            var_idx = var["ReportDataDictionaryIndex"]
            heat_query = f"""
            SELECT
                rd.Value
            FROM
                ReportData rd
            JOIN
                Time t ON rd.TimeIndex = t.TimeIndex
            WHERE
                rd.ReportDataDictionaryIndex = {var_idx}
                AND t.WarmupFlag = 0
            ORDER BY
                rd.TimeIndex
            """
            heat_df = pd.read_sql_query(heat_query, conn)
            timeseries_data["heating_loads"][zone_name] = heat_df["Value"].tolist()

        # Extract cooling loads
        for _, var in cool_vars.iterrows():
            zone_name = var["KeyValue"]
            var_idx = var["ReportDataDictionaryIndex"]
            cool_query = f"""
            SELECT
                rd.Value
            FROM
                ReportData rd
            JOIN
                Time t ON rd.TimeIndex = t.TimeIndex
            WHERE
                rd.ReportDataDictionaryIndex = {var_idx}
                AND t.WarmupFlag = 0
            ORDER BY
                rd.TimeIndex
            """
            cool_df = pd.read_sql_query(cool_query, conn)
            timeseries_data["cooling_loads"][zone_name] = cool_df["Value"].tolist()

        conn.close()

        logger.info(
            "timeseries_parsed",
            energy_points=len(timeseries_data["energy_consumption"]),
            zones=len(timeseries_data["zone_temperatures"]),
        )

        return timeseries_data

    except Exception as e:
        logger.error("timeseries_parsing_failed", error=str(e), exc_info=True)
        return {}
