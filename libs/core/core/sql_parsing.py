"""Parse EnergyPlus SQL output for timeseries data.

This module provides utilities for extracting timeseries data from EnergyPlus
SQL output files. It is used by both the API (for serving timeseries endpoints)
and the simulator (for post-processing results).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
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
        heating_setpoint_vars = dict_df[
            dict_df["Name"].str.contains(
                "Zone Thermostat Heating Setpoint Temperature", case=False, na=False
            )
        ]
        cooling_setpoint_vars = dict_df[
            dict_df["Name"].str.contains(
                "Zone Thermostat Cooling Setpoint Temperature", case=False, na=False
            )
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
            "heating_setpoints": {},
            "cooling_setpoints": {},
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

        # Extract heating setpoint temperatures (parameterized)
        for _, var in heating_setpoint_vars.iterrows():
            zone_name = str(var["KeyValue"])
            var_idx = int(var["ReportDataDictionaryIndex"])
            setpoint_query = """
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
            setpoint_df = pd.read_sql_query(setpoint_query, conn, params=(var_idx, env_period_idx))
            timeseries_data["heating_setpoints"][zone_name] = setpoint_df["Value"].tolist()

        # Extract cooling setpoint temperatures (parameterized)
        for _, var in cooling_setpoint_vars.iterrows():
            zone_name = str(var["KeyValue"])
            var_idx = int(var["ReportDataDictionaryIndex"])
            setpoint_query = """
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
            setpoint_df = pd.read_sql_query(setpoint_query, conn, params=(var_idx, env_period_idx))
            timeseries_data["cooling_setpoints"][zone_name] = setpoint_df["Value"].tolist()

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


@dataclass
class LoadComponent:
    """A single component of a peak load breakdown."""

    name: str
    value_w: float
    category: str  # 'internal', 'envelope', 'infiltration', 'hvac'


@dataclass
class ZonePeakLoadBreakdown:
    """Peak load breakdown for a single zone."""

    zone_name: str
    time_of_peak: str
    components: list[LoadComponent]
    total_load_w: float


@dataclass
class PeakLoadComponents:
    """Complete peak load component data for cooling or heating."""

    load_type: str  # 'cooling' or 'heating'
    zones: list[ZonePeakLoadBreakdown]


def _categorize_component(column_name: str) -> str:
    """Categorize a load component by type."""
    if any(kw in column_name.lower() for kw in ["equipment", "lights", "people"]):
        return "internal"
    if any(kw in column_name.lower() for kw in ["opaque", "window"]):
        return "envelope"
    if "infiltration" in column_name.lower() or "interzone" in column_name.lower():
        return "infiltration"
    if "hvac" in column_name.lower():
        return "hvac"
    return "other"


def _simplify_component_name(column_name: str) -> str:
    """Simplify EnergyPlus column names for display."""
    # Map verbose EnergyPlus names to user-friendly labels
    name_map = {
        "Equipment Sensible Heat Addition": "Equipment",
        "Equipment Sensible Heat Removal": "Equipment (removal)",
        "Lights Sensible Heat Addition": "Lighting",
        "People Sensible Heat Addition": "People",
        "Opaque Surface Conduction and Other Heat Addition": "Walls & Roof",
        "Opaque Surface Conduction and Other Heat Removal": "Walls & Roof (loss)",
        "Window Heat Addition": "Windows (solar + conduction)",
        "Window Heat Removal": "Windows (loss)",
        "Infiltration Heat Addition": "Infiltration",
        "Infiltration Heat Removal": "Infiltration (loss)",
        "Interzone Air Transfer Heat Addition": "Interzone Transfer",
        "Interzone Air Transfer Heat Removal": "Interzone Transfer (loss)",
        "HVAC Terminal Unit Sensible Air Cooling": "HVAC Cooling",
        "HVAC Terminal Unit Sensible Air Heating": "HVAC Heating",
        "HVAC Input Cooled Surface Cooling": "Radiant Cooling",
        "HVAC Input Heated Surface Heating": "Radiant Heating",
        "HVAC Zone Eq & Other Sensible Air Cooling": "Zone Equipment Cooling",
        "HVAC Zone Eq & Other Sensible Air Heating": "Zone Equipment Heating",
    }
    return name_map.get(column_name, column_name)


def parse_peak_load_components(sql_path: Path) -> dict[str, PeakLoadComponents]:
    """
    Parse peak cooling and heating load component breakdowns from EnergyPlus SQL output.

    Extracts data from the "Peak Cooling Sensible Heat Gain Components" and
    "Peak Heating Sensible Heat Gain Components" tables.

    Args:
        sql_path: Path to eplusout.sql file

    Returns:
        Dictionary with 'cooling' and 'heating' keys, each containing PeakLoadComponents
    """
    if not sql_path.exists():
        logger.warning("sql_file_not_found", path=sql_path.as_posix())
        return {}

    try:
        conn = sqlite3.connect(sql_path.as_posix())

        result: dict[str, PeakLoadComponents] = {}

        for load_type, table_name in [
            ("cooling", "Peak Cooling Sensible Heat Gain Components"),
            ("heating", "Peak Heating Sensible Heat Gain Components"),
        ]:
            # Query all data from the peak load components table
            query = """
            SELECT RowName, ColumnName, Value, Units
            FROM TabularDataWithStrings
            WHERE TableName = ?
            ORDER BY RowName, ColumnName
            """
            df = pd.read_sql_query(query, conn, params=(table_name,))

            if df.empty:
                logger.warning(f"no_{load_type}_peak_components_found", path=sql_path.as_posix())
                continue

            # Get unique zones
            zone_names = df["RowName"].unique()

            zones: list[ZonePeakLoadBreakdown] = []

            for zone_name in zone_names:
                zone_df = df[df["RowName"] == zone_name]

                # Extract time of peak
                time_row = zone_df[zone_df["ColumnName"] == "Time of Peak {TIMESTAMP}"]
                time_of_peak = str(time_row["Value"].iloc[0]) if not time_row.empty else "Unknown"

                # Extract load components (exclude time and HVAC response)
                components: list[LoadComponent] = []
                total_gains = 0.0

                for _, row in zone_df.iterrows():
                    col_name = str(row["ColumnName"])

                    # Skip non-numeric columns and HVAC response (we want to show what drives load)
                    if col_name == "Time of Peak {TIMESTAMP}":
                        continue
                    if "HVAC" in col_name:
                        continue  # Skip HVAC response - it's the output, not the driver

                    try:
                        value = float(row["Value"])
                    except (ValueError, TypeError):
                        continue

                    # Skip zero values
                    if abs(value) < 0.1:
                        continue

                    components.append(
                        LoadComponent(
                            name=_simplify_component_name(col_name),
                            value_w=value,
                            category=_categorize_component(col_name),
                        )
                    )

                    # Sum positive values for total (gains for cooling, losses for heating)
                    if load_type == "cooling" and value > 0:
                        total_gains += value
                    elif load_type == "heating" and value < 0:
                        total_gains += abs(value)

                # Sort components by absolute value (largest contributors first)
                components.sort(key=lambda c: abs(c.value_w), reverse=True)

                zones.append(
                    ZonePeakLoadBreakdown(
                        zone_name=zone_name,
                        time_of_peak=time_of_peak,
                        components=components,
                        total_load_w=total_gains,
                    )
                )

            # Sort zones: Total Facility first, then by total load
            zones.sort(key=lambda z: (0 if z.zone_name == "Total Facility" else 1, -z.total_load_w))

            result[load_type] = PeakLoadComponents(load_type=load_type, zones=zones)

        conn.close()

        logger.info(
            "peak_load_components_parsed",
            cooling_zones=len(result.get("cooling", PeakLoadComponents("cooling", [])).zones),
            heating_zones=len(result.get("heating", PeakLoadComponents("heating", [])).zones),
        )

        return result

    except Exception as e:
        logger.error("peak_load_components_parsing_failed", error=str(e), exc_info=True)
        return {}
