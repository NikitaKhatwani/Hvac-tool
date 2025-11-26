"""Parse EnergyPlus simulation results."""

import sqlite3
from calendar import month_name
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from core.logging import get_logger

logger = get_logger(__name__)

# Type alias for zone classification
ZoneType = Literal["core", "perimeter"]


def parse_results(
    output_dir: Path,
    progress_callback: Callable[[float, str], None] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """
    Parse EnergyPlus output files to extract metrics and zone results.

    Args:
        output_dir: Directory containing simulation outputs (eplusout.sql, etc.)
        progress_callback: Optional callback(percent, message) for progress updates

    Returns:
        Tuple of (overall_metrics, zone_results) where:
        - overall_metrics: Dict with RunPeriod names as keys, metrics as values
          Example: {"Annual": {"floor_area_m2": X, ...}, "Winter": {...}}
        - zone_results: List of zone result dicts, each with run_period_name field
    """
    sql_path = output_dir / "eplusout.sql"

    if not sql_path.exists():
        logger.warning("sql_output_not_found", path=sql_path.as_posix())
        return {}, []

    try:
        # Connect to SQLite database
        conn = sqlite3.connect(sql_path.as_posix())

        # Extract overall metrics (per RunPeriod)
        metrics = extract_overall_metrics(conn)

        # Extract zone-level results (for all RunPeriods) with progress reporting
        zones = extract_zone_results(conn, progress_callback=progress_callback)

        conn.close()

        run_periods_count = len(metrics)
        logger.info(
            "results_parsed",
            run_periods=run_periods_count,
            zone_results_count=len(zones),
        )

        return metrics, zones

    except Exception as e:
        logger.error("parsing_failed", error=str(e), exc_info=True)
        return {}, []


def detect_run_periods(conn: sqlite3.Connection) -> list[str]:
    """
    Detect RunPeriods from EnergyPlus SQL database.

    Args:
        conn: SQLite database connection

    Returns:
        List of RunPeriod names (e.g., ["Annual", "Winter", "Summer"])
        Returns ["Annual"] if no RunPeriods table exists (single period assumed)
    """
    try:
        # Check if EnvironmentPeriods table exists (EnergyPlus standard table)
        table_check_query = """
        SELECT name FROM sqlite_master
        WHERE name='EnvironmentPeriods'
        """
        table_result = pd.read_sql_query(table_check_query, conn)

        if table_result.empty:
            logger.warning("no_environment_periods_table", assuming_single_period=True)
            return ["Annual"]

        # Query environment periods and filter for RunPeriod types
        run_periods_query = """
        SELECT EnvironmentName, EnvironmentType
        FROM EnvironmentPeriods
        WHERE EnvironmentType = 3
        """  # EnvironmentType = 3 indicates RunPeriod (vs. SizingPeriod)

        run_periods_df = pd.read_sql_query(run_periods_query, conn)

        if run_periods_df.empty:
            logger.info("no_run_periods_found", assuming_single_period=True)
            return ["Annual"]

        period_names = run_periods_df["EnvironmentName"].tolist()
        logger.info("run_periods_detected", count=len(period_names), names=period_names)

        return period_names

    except Exception as e:
        logger.error("run_period_detection_failed", error=str(e), exc_info=True)
        return ["Annual"]  # Fallback to single period


def get_zone_types(conn: sqlite3.Connection) -> dict[str, ZoneType]:
    """
    Determine zone types (core vs perimeter) from EnergyPlus SQL database.

    A zone is classified as 'perimeter' if it has any exterior walls
    (surfaces with ClassName='Wall' and ExtBoundCond=0).
    Otherwise, it is classified as 'core'.

    Args:
        conn: SQLite database connection

    Returns:
        Dictionary mapping zone names to zone types ('core' or 'perimeter')
    """
    query = """
    SELECT
        z.ZoneName,
        CASE
            WHEN SUM(
                CASE
                    WHEN s.ClassName = 'Wall'
                         AND s.ExtBoundCond = 0
                    THEN 1
                    ELSE 0
                END
            ) > 0 THEN 'perimeter'
            ELSE 'core'
        END AS ZoneType
    FROM
        Zones z
    LEFT JOIN
        Surfaces s
            ON s.ZoneIndex = z.ZoneIndex
    GROUP BY
        z.ZoneIndex,
        z.ZoneName
    """
    try:
        df = pd.read_sql_query(query, conn)
        zone_types = dict(zip(df["ZoneName"], df["ZoneType"], strict=True))
        logger.info("zone_types_detected", zone_count=len(zone_types), types=zone_types)
        return zone_types
    except Exception as e:
        logger.warning("zone_type_detection_failed", error=str(e))
        return {}  # Return empty dict, caller will use fallback logic


def calculate_coincident_peaks(
    conn: sqlite3.Connection, run_period_name: str, zone_name: str | None = None
) -> tuple[float, float]:
    """
    Calculate coincident (concurrent) peak heating and cooling loads from timeseries data.

    For whole-building analysis: Sums all zone loads at each timestep, then finds the maximum
    across all timesteps. This gives the true concurrent peak that would size central equipment.

    For single zone analysis: Returns the maximum load for that zone across all timesteps.

    Args:
        conn: SQLite database connection
        run_period_name: Name of the RunPeriod to analyze
        zone_name: Specific zone name, or None for whole-building

    Returns:
        Tuple of (peak_heat_w, peak_cool_w) in watts
    """
    try:
        # Get EnvironmentPeriodIndex for this RunPeriod
        env_query = """
        SELECT EnvironmentPeriodIndex
        FROM EnvironmentPeriods
        WHERE EnvironmentName = ? AND EnvironmentType = 3
        LIMIT 1
        """
        env_df = pd.read_sql_query(env_query, conn, params=(run_period_name,))
        if env_df.empty:
            logger.warning("run_period_not_found_for_peaks", name=run_period_name)
            return (0.0, 0.0)

        env_period_idx = int(env_df["EnvironmentPeriodIndex"].iloc[0])

        # Query heating and cooling variable indices
        if zone_name:
            # Single zone query
            heating_vars_query = """
            SELECT ReportDataDictionaryIndex, KeyValue
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND Name = 'Zone Air System Sensible Heating Rate'
                AND KeyValue = ?
            """
            cooling_vars_query = """
            SELECT ReportDataDictionaryIndex, KeyValue
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND Name = 'Zone Air System Sensible Cooling Rate'
                AND KeyValue = ?
            """
            heating_vars = pd.read_sql_query(heating_vars_query, conn, params=(zone_name,))
            cooling_vars = pd.read_sql_query(cooling_vars_query, conn, params=(zone_name,))
        else:
            # Whole-building query (all zones)
            heating_vars_query = """
            SELECT ReportDataDictionaryIndex, KeyValue
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND Name = 'Zone Air System Sensible Heating Rate'
            """
            cooling_vars_query = """
            SELECT ReportDataDictionaryIndex, KeyValue
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND Name = 'Zone Air System Sensible Cooling Rate'
            """
            heating_vars = pd.read_sql_query(heating_vars_query, conn)
            cooling_vars = pd.read_sql_query(cooling_vars_query, conn)

        # Check if both heating and cooling are empty - only then return early
        if heating_vars.empty and cooling_vars.empty:
            logger.warning("no_heating_or_cooling_variables_for_peaks", zone=zone_name)
            return (0.0, 0.0)

        heating_idx_list = (
            heating_vars["ReportDataDictionaryIndex"].tolist() if not heating_vars.empty else []
        )
        cooling_idx_list = (
            cooling_vars["ReportDataDictionaryIndex"].tolist() if not cooling_vars.empty else []
        )

        # Query peak heating - use SQL aggregation for performance
        # This pushes GROUP BY and MAX to SQLite instead of loading all data into pandas
        peak_heat_w = 0.0
        if heating_idx_list:
            heating_placeholders = ",".join("?" * len(heating_idx_list))
            heating_query = f"""
            SELECT MAX(timestep_total) as peak_heat
            FROM (
                SELECT t.TimeIndex, SUM(rd.Value) as timestep_total
                FROM ReportData rd
                JOIN Time t ON rd.TimeIndex = t.TimeIndex
                WHERE rd.ReportDataDictionaryIndex IN ({heating_placeholders})
                    AND t.EnvironmentPeriodIndex = ?
                    AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)
                GROUP BY t.TimeIndex
            )
            """  # noqa: S608
            result = pd.read_sql_query(
                heating_query, conn, params=(*heating_idx_list, env_period_idx)
            )

            if not result.empty and result["peak_heat"].iloc[0] is not None:
                peak_heat_w = float(result["peak_heat"].iloc[0])

        # Query peak cooling - use SQL aggregation for performance
        peak_cool_w = 0.0
        if cooling_idx_list:
            cooling_placeholders = ",".join("?" * len(cooling_idx_list))
            cooling_query = f"""
            SELECT MAX(timestep_total) as peak_cool
            FROM (
                SELECT t.TimeIndex, SUM(rd.Value) as timestep_total
                FROM ReportData rd
                JOIN Time t ON rd.TimeIndex = t.TimeIndex
                WHERE rd.ReportDataDictionaryIndex IN ({cooling_placeholders})
                    AND t.EnvironmentPeriodIndex = ?
                    AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)
                GROUP BY t.TimeIndex
            )
            """  # noqa: S608
            result = pd.read_sql_query(
                cooling_query, conn, params=(*cooling_idx_list, env_period_idx)
            )

            if not result.empty and result["peak_cool"].iloc[0] is not None:
                peak_cool_w = float(result["peak_cool"].iloc[0])

        logger.info(
            "coincident_peaks_calculated",
            zone=zone_name or "whole_building",
            peak_heat_w=round(peak_heat_w, 2),
            peak_cool_w=round(peak_cool_w, 2),
        )

        return (peak_heat_w, peak_cool_w)

    except Exception as e:
        logger.error("coincident_peak_calculation_failed", error=str(e), exc_info=True)
        return (0.0, 0.0)


def calculate_monthly_eflh(
    conn: sqlite3.Connection, run_period_name: str, zone_name: str | None = None
) -> dict[str, dict[str, float]]:
    """
    Calculate monthly Equivalent Full Load Hours (EFLH) for heating and cooling.

    EFLH = Monthly Energy (kWh) / Annual Peak Load (kW)

    For whole-building, calculates coincident peak (maximum of sum across zones at each timestep).

    Args:
        conn: SQLite database connection
        run_period_name: Name of the RunPeriod to analyze
        zone_name: Specific zone name, or None for whole-building

    Returns:
        Dictionary with monthly EFLH values:
        {
            "january": {"heating_eflh": X, "cooling_eflh": Y},
            "february": {...},
            ...
        }
    """
    try:
        # Get EnvironmentPeriodIndex for this RunPeriod (parameterized query)
        env_query = """
        SELECT EnvironmentPeriodIndex
        FROM EnvironmentPeriods
        WHERE EnvironmentName = ? AND EnvironmentType = 3
        LIMIT 1
        """
        env_df = pd.read_sql_query(env_query, conn, params=(run_period_name,))
        if env_df.empty:
            logger.warning("run_period_not_found", name=run_period_name)
            return {}

        env_period_idx = int(env_df["EnvironmentPeriodIndex"].iloc[0])

        # Query heating and cooling variable indices (parameterized)
        if zone_name:
            heating_vars_query = """
            SELECT ReportDataDictionaryIndex, KeyValue
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND (Name LIKE '%Heating%Rate%' OR Name LIKE '%Heating%Energy%')
                AND KeyValue = ?
            """
            cooling_vars_query = """
            SELECT ReportDataDictionaryIndex, KeyValue
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND (Name LIKE '%Cooling%Rate%' OR Name LIKE '%Cooling%Energy%')
                AND KeyValue = ?
            """
            heating_vars = pd.read_sql_query(heating_vars_query, conn, params=(zone_name,))
            cooling_vars = pd.read_sql_query(cooling_vars_query, conn, params=(zone_name,))
        else:
            heating_vars_query = """
            SELECT ReportDataDictionaryIndex, KeyValue
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND (Name LIKE '%Heating%Rate%' OR Name LIKE '%Heating%Energy%')
            """
            cooling_vars_query = """
            SELECT ReportDataDictionaryIndex, KeyValue
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND (Name LIKE '%Cooling%Rate%' OR Name LIKE '%Cooling%Energy%')
            """
            heating_vars = pd.read_sql_query(heating_vars_query, conn)
            cooling_vars = pd.read_sql_query(cooling_vars_query, conn)

        if heating_vars.empty:
            logger.warning("no_heating_cooling_variables", zone=zone_name)
            return {}

        heating_idx_list = heating_vars["ReportDataDictionaryIndex"].tolist()
        cooling_idx_list = (
            cooling_vars["ReportDataDictionaryIndex"].tolist() if not cooling_vars.empty else []
        )

        # Batch query all heating data for the year (fixes N+1 query issue)
        if heating_idx_list:
            heating_placeholders = ",".join("?" * len(heating_idx_list))
            heating_batch_query = f"""
            SELECT rd.Value, t.TimeIndex, t.Month
            FROM ReportData rd
            JOIN Time t ON rd.TimeIndex = t.TimeIndex
            WHERE rd.ReportDataDictionaryIndex IN ({heating_placeholders})
                AND t.EnvironmentPeriodIndex = ?
                AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)
            """  # noqa: S608
            heating_data = pd.read_sql_query(
                heating_batch_query, conn, params=(*heating_idx_list, env_period_idx)
            )
        else:
            heating_data = pd.DataFrame()

        # Batch query all cooling data for the year
        if cooling_idx_list:
            cooling_placeholders = ",".join("?" * len(cooling_idx_list))
            cooling_batch_query = f"""
            SELECT rd.Value, t.TimeIndex, t.Month
            FROM ReportData rd
            JOIN Time t ON rd.TimeIndex = t.TimeIndex
            WHERE rd.ReportDataDictionaryIndex IN ({cooling_placeholders})
                AND t.EnvironmentPeriodIndex = ?
                AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)
            """  # noqa: S608
            cooling_data = pd.read_sql_query(
                cooling_batch_query, conn, params=(*cooling_idx_list, env_period_idx)
            )
        else:
            cooling_data = pd.DataFrame()

        # Calculate coincident peaks and monthly energy
        monthly_eflh: dict[str, dict[str, float]] = {}

        for month_num in range(1, 13):
            month_key = month_name[month_num].lower()

            # Filter data for this month
            month_heating = heating_data[heating_data["Month"] == month_num]
            month_cooling = cooling_data[cooling_data["Month"] == month_num]

            # For whole-building: sum across zones at each timestep, then get peak (coincident)
            # For single zone: just get the values directly
            if not month_heating.empty:
                # Group by TimeIndex and sum to get coincident load
                heating_by_time = month_heating.groupby("TimeIndex")["Value"].sum()
                heating_energy = heating_by_time.sum() / 1000.0  # kWh
                heating_peak = heating_by_time.max() / 1000.0  # kW (coincident peak)
            else:
                heating_energy = 0.0
                heating_peak = 0.0

            if not month_cooling.empty:
                cooling_by_time = month_cooling.groupby("TimeIndex")["Value"].sum()
                cooling_energy = cooling_by_time.sum() / 1000.0  # kWh
                cooling_peak = cooling_by_time.max() / 1000.0  # kW (coincident peak)
            else:
                cooling_energy = 0.0
                cooling_peak = 0.0

            monthly_eflh[month_key] = {
                "_heating_energy_kwh": heating_energy,
                "_cooling_energy_kwh": cooling_energy,
                "_heating_peak_kw": heating_peak,
                "_cooling_peak_kw": cooling_peak,
            }

        # Calculate annual peaks (max across all months)
        annual_heating_peak = max(
            (monthly_eflh[m]["_heating_peak_kw"] for m in monthly_eflh), default=0.0
        )
        annual_cooling_peak = max(
            (monthly_eflh[m]["_cooling_peak_kw"] for m in monthly_eflh), default=0.0
        )

        # Calculate EFLH for each month using annual peak
        for month_key in monthly_eflh:
            heating_energy = monthly_eflh[month_key]["_heating_energy_kwh"]
            cooling_energy = monthly_eflh[month_key]["_cooling_energy_kwh"]

            # EFLH = Energy / Peak (handle division by zero)
            heating_eflh = heating_energy / annual_heating_peak if annual_heating_peak > 0 else 0.0
            cooling_eflh = cooling_energy / annual_cooling_peak if annual_cooling_peak > 0 else 0.0

            # Store final EFLH values (remove intermediate calculation fields)
            monthly_eflh[month_key] = {
                "heating_eflh": round(heating_eflh, 2),
                "cooling_eflh": round(cooling_eflh, 2),
            }

        logger.info(
            "monthly_eflh_calculated",
            zone=zone_name or "whole_building",
            annual_heating_peak_kw=round(annual_heating_peak, 2),
            annual_cooling_peak_kw=round(annual_cooling_peak, 2),
        )

        return monthly_eflh

    except Exception as e:
        logger.error("monthly_eflh_calculation_failed", error=str(e), exc_info=True)
        return {}


def calculate_temperature_bins(
    conn: sqlite3.Connection, run_period_name: str, zone_name: str | None = None
) -> dict[str, dict[str, dict[str, float]] | dict[str, float]]:
    """
    Calculate heating and cooling energy binned by outdoor air temperature.

    Creates two sets of bins:
    - Fahrenheit: 5°F increments from -15°F to 115°F for EoL Calculator compatibility
      Format: "[-15,-10)", "[-10,-5)", ... "[110,115)"
    - Celsius: 5°C increments from -30°C to 50°C
      Format: "[-30,-25)", "[-25,-20)", ... "[45,50)"

    Also extracts ventilation load components when available from EnergyPlus outputs.

    Args:
        conn: SQLite database connection
        run_period_name: Name of the RunPeriod to analyze
        zone_name: Specific zone name, or None for whole-building

    Returns:
        Dictionary with temperature bins:
        {
            "fahrenheit": {"[-15,-10)": {"heating_kwh": X, "cooling_kwh": Y}, ...},
            "celsius": {"[-30,-25)": {"heating_kwh": X, "cooling_kwh": Y}, ...},
            "ventilation_heating": {"[-15,-10)": X, ...},  # Normalized percentages
            "ventilation_cooling": {"[-15,-10)": X, ...}   # Normalized percentages
        }
    """
    try:
        # Get EnvironmentPeriodIndex for this RunPeriod (parameterized)
        env_query = """
        SELECT EnvironmentPeriodIndex
        FROM EnvironmentPeriods
        WHERE EnvironmentName = ? AND EnvironmentType = 3
        LIMIT 1
        """
        env_df = pd.read_sql_query(env_query, conn, params=(run_period_name,))
        if env_df.empty:
            logger.warning("run_period_not_found", name=run_period_name)
            return {
                "fahrenheit": {},
                "celsius": {},
                "ventilation_heating": {},
                "ventilation_cooling": {},
            }

        env_period_idx = int(env_df["EnvironmentPeriodIndex"].iloc[0])

        # Get outdoor temperature variable index
        temp_var_query = """
        SELECT ReportDataDictionaryIndex
        FROM ReportDataDictionary
        WHERE Name = 'Site Outdoor Air Drybulb Temperature'
            AND ReportingFrequency = 'Hourly'
        LIMIT 1
        """
        temp_var_df = pd.read_sql_query(temp_var_query, conn)

        if temp_var_df.empty:
            logger.warning("outdoor_temperature_variable_not_found")
            return {
                "fahrenheit": {},
                "celsius": {},
                "ventilation_heating": {},
                "ventilation_cooling": {},
            }

        temp_var_idx = int(temp_var_df["ReportDataDictionaryIndex"].iloc[0])

        # Get heating and cooling variable indices (parameterized)
        if zone_name:
            heating_vars_query = """
            SELECT ReportDataDictionaryIndex
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND (Name LIKE '%Heating%Rate%' OR Name LIKE '%Heating%Energy%')
                AND KeyValue = ?
            """
            cooling_vars_query = """
            SELECT ReportDataDictionaryIndex
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND (Name LIKE '%Cooling%Rate%' OR Name LIKE '%Cooling%Energy%')
                AND KeyValue = ?
            """
            heating_vars = pd.read_sql_query(heating_vars_query, conn, params=(zone_name,))
            cooling_vars = pd.read_sql_query(cooling_vars_query, conn, params=(zone_name,))
        else:
            heating_vars_query = """
            SELECT ReportDataDictionaryIndex
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND (Name LIKE '%Heating%Rate%' OR Name LIKE '%Heating%Energy%')
            """
            cooling_vars_query = """
            SELECT ReportDataDictionaryIndex
            FROM ReportDataDictionary
            WHERE ReportingFrequency = 'Hourly'
                AND (Name LIKE '%Cooling%Rate%' OR Name LIKE '%Cooling%Energy%')
            """
            heating_vars = pd.read_sql_query(heating_vars_query, conn)
            cooling_vars = pd.read_sql_query(cooling_vars_query, conn)

        # Get all variable indices
        heating_idx_list = (
            heating_vars["ReportDataDictionaryIndex"].tolist() if not heating_vars.empty else []
        )
        cooling_idx_list = (
            cooling_vars["ReportDataDictionaryIndex"].tolist() if not cooling_vars.empty else []
        )

        if not heating_idx_list and not cooling_idx_list:
            logger.warning("no_heating_cooling_variables", zone=zone_name)
            return {
                "fahrenheit": {},
                "celsius": {},
                "ventilation_heating": {},
                "ventilation_cooling": {},
            }

        # Query timeseries data: outdoor temp (parameterized)
        timeseries_query = """
        SELECT
            t.TimeIndex,
            temp.Value as OutdoorTemp,
            t.Month, t.Day, t.Hour
        FROM Time t
        JOIN ReportData temp ON t.TimeIndex = temp.TimeIndex
        WHERE temp.ReportDataDictionaryIndex = ?
            AND t.EnvironmentPeriodIndex = ?
            AND (t.WarmupFlag = 0 OR t.WarmupFlag IS NULL)
        ORDER BY t.TimeIndex
        """
        timeseries_df = pd.read_sql_query(
            timeseries_query, conn, params=(temp_var_idx, env_period_idx)
        )

        if timeseries_df.empty:
            logger.warning("no_timeseries_data")
            return {
                "fahrenheit": {},
                "celsius": {},
                "ventilation_heating": {},
                "ventilation_cooling": {},
            }

        # Batch query heating loads (fixes N+1 query issue)
        if heating_idx_list:
            heating_placeholders = ",".join("?" * len(heating_idx_list))
            heating_batch_query = f"""
            SELECT rd.TimeIndex, rd.ReportDataDictionaryIndex, rd.Value
            FROM ReportData rd
            WHERE rd.ReportDataDictionaryIndex IN ({heating_placeholders})
            """  # noqa: S608
            heating_data = pd.read_sql_query(heating_batch_query, conn, params=heating_idx_list)

            # Sum across zones for each timestep (coincident)
            heating_sum = heating_data.groupby("TimeIndex")["Value"].sum().reset_index()
            heating_sum.columns = ["TimeIndex", "HeatingLoad"]

            # Merge with timeseries
            timeseries_df = timeseries_df.merge(heating_sum, on="TimeIndex", how="left")
            timeseries_df["HeatingLoad"] = timeseries_df["HeatingLoad"].fillna(0)
        else:
            timeseries_df["HeatingLoad"] = 0.0

        # Batch query cooling loads
        if cooling_idx_list:
            cooling_placeholders = ",".join("?" * len(cooling_idx_list))
            cooling_batch_query = f"""
            SELECT rd.TimeIndex, rd.ReportDataDictionaryIndex, rd.Value
            FROM ReportData rd
            WHERE rd.ReportDataDictionaryIndex IN ({cooling_placeholders})
            """  # noqa: S608
            cooling_data = pd.read_sql_query(cooling_batch_query, conn, params=cooling_idx_list)

            # Sum across zones for each timestep (coincident)
            cooling_sum = cooling_data.groupby("TimeIndex")["Value"].sum().reset_index()
            cooling_sum.columns = ["TimeIndex", "CoolingLoad"]

            # Merge with timeseries
            timeseries_df = timeseries_df.merge(cooling_sum, on="TimeIndex", how="left")
            timeseries_df["CoolingLoad"] = timeseries_df["CoolingLoad"].fillna(0)
        else:
            timeseries_df["CoolingLoad"] = 0.0

        # Convert loads from W to kWh (hourly data: W * 1 hour / 1000)
        timeseries_df["HeatingEnergy_kWh"] = timeseries_df["HeatingLoad"] / 1000.0
        timeseries_df["CoolingEnergy_kWh"] = timeseries_df["CoolingLoad"] / 1000.0

        # Create Fahrenheit bins (5°F from -15°F to 115°F for EoL Calculator)
        temp_f = timeseries_df["OutdoorTemp"] * 9 / 5 + 32  # Convert C to F

        # Fixed bin range: -15°F to 115°F in 5°F increments (26 bins total)
        fahrenheit_bins: dict[str, dict[str, float]] = {}

        for bin_lower in range(-15, 115, 5):
            bin_upper = bin_lower + 5
            # Format: "[lower, upper)" matching EoL Calculator column format (note space after comma)
            bin_key = f"[{bin_lower}, {bin_upper})"

            mask = (temp_f >= bin_lower) & (temp_f < bin_upper)
            heating_kwh = timeseries_df.loc[mask, "HeatingEnergy_kWh"].sum()
            cooling_kwh = timeseries_df.loc[mask, "CoolingEnergy_kWh"].sum()

            fahrenheit_bins[bin_key] = {
                "heating_kwh": round(float(heating_kwh), 4),
                "cooling_kwh": round(float(cooling_kwh), 4),
            }

        # Create Celsius bins (5°C from -30°C to 50°C)
        temp_c = timeseries_df["OutdoorTemp"]  # Already in C

        # Fixed bin range: -30°C to 50°C in 5°C increments (16 bins total)
        celsius_bins: dict[str, dict[str, float]] = {}

        for bin_lower in range(-30, 50, 5):
            bin_upper = bin_lower + 5
            # Format: "[lower,upper)" matching interval notation
            bin_key = f"[{bin_lower},{bin_upper})"

            mask = (temp_c >= bin_lower) & (temp_c < bin_upper)
            heating_kwh = timeseries_df.loc[mask, "HeatingEnergy_kWh"].sum()
            cooling_kwh = timeseries_df.loc[mask, "CoolingEnergy_kWh"].sum()

            celsius_bins[bin_key] = {
                "heating_kwh": round(float(heating_kwh), 4),
                "cooling_kwh": round(float(cooling_kwh), 4),
            }

        # Query ventilation load variables (if available in EnergyPlus output)
        vent_heating_bins: dict[str, float] = {}
        vent_cooling_bins: dict[str, float] = {}

        vent_heat_query = """
        SELECT ReportDataDictionaryIndex
        FROM ReportDataDictionary
        WHERE ReportingFrequency = 'Hourly'
            AND Name = 'Zone Mechanical Ventilation Heating Load Increase Energy'
        """
        vent_cool_query = """
        SELECT ReportDataDictionaryIndex
        FROM ReportDataDictionary
        WHERE ReportingFrequency = 'Hourly'
            AND Name = 'Zone Mechanical Ventilation Cooling Load Increase Energy'
        """

        vent_heat_vars = pd.read_sql_query(vent_heat_query, conn)
        vent_cool_vars = pd.read_sql_query(vent_cool_query, conn)

        # Process ventilation heating loads if available
        if not vent_heat_vars.empty:
            vent_heat_idx_list = vent_heat_vars["ReportDataDictionaryIndex"].tolist()
            vent_heat_placeholders = ",".join("?" * len(vent_heat_idx_list))
            vent_heat_batch_query = f"""
            SELECT rd.TimeIndex, SUM(rd.Value) as VentHeatLoad
            FROM ReportData rd
            WHERE rd.ReportDataDictionaryIndex IN ({vent_heat_placeholders})
            GROUP BY rd.TimeIndex
            """  # noqa: S608
            vent_heat_data = pd.read_sql_query(
                vent_heat_batch_query, conn, params=vent_heat_idx_list
            )
            if not vent_heat_data.empty:
                timeseries_df = timeseries_df.merge(vent_heat_data, on="TimeIndex", how="left")
                timeseries_df["VentHeatLoad"] = timeseries_df["VentHeatLoad"].fillna(0)
                timeseries_df["VentHeatEnergy_kWh"] = timeseries_df["VentHeatLoad"] / 1000.0

                # Calculate ventilation heating bins (normalized)
                total_vent_heat = timeseries_df["VentHeatEnergy_kWh"].sum()
                for bin_lower in range(-15, 115, 5):
                    bin_upper = bin_lower + 5
                    bin_key = f"[{bin_lower}, {bin_upper})"
                    mask = (temp_f >= bin_lower) & (temp_f < bin_upper)
                    bin_energy = timeseries_df.loc[mask, "VentHeatEnergy_kWh"].sum()
                    # Store normalized percentage
                    vent_heating_bins[bin_key] = (
                        round(float(bin_energy / total_vent_heat), 6)
                        if total_vent_heat > 0
                        else 0.0
                    )

        # Process ventilation cooling loads if available
        if not vent_cool_vars.empty:
            vent_cool_idx_list = vent_cool_vars["ReportDataDictionaryIndex"].tolist()
            vent_cool_placeholders = ",".join("?" * len(vent_cool_idx_list))
            vent_cool_batch_query = f"""
            SELECT rd.TimeIndex, SUM(rd.Value) as VentCoolLoad
            FROM ReportData rd
            WHERE rd.ReportDataDictionaryIndex IN ({vent_cool_placeholders})
            GROUP BY rd.TimeIndex
            """  # noqa: S608
            vent_cool_data = pd.read_sql_query(
                vent_cool_batch_query, conn, params=vent_cool_idx_list
            )
            if not vent_cool_data.empty:
                timeseries_df = timeseries_df.merge(vent_cool_data, on="TimeIndex", how="left")
                timeseries_df["VentCoolLoad"] = timeseries_df["VentCoolLoad"].fillna(0)
                timeseries_df["VentCoolEnergy_kWh"] = timeseries_df["VentCoolLoad"] / 1000.0

                # Calculate ventilation cooling bins (normalized)
                total_vent_cool = timeseries_df["VentCoolEnergy_kWh"].sum()
                for bin_lower in range(-15, 115, 5):
                    bin_upper = bin_lower + 5
                    bin_key = f"[{bin_lower}, {bin_upper})"
                    mask = (temp_f >= bin_lower) & (temp_f < bin_upper)
                    bin_energy = timeseries_df.loc[mask, "VentCoolEnergy_kWh"].sum()
                    # Store normalized percentage
                    vent_cooling_bins[bin_key] = (
                        round(float(bin_energy / total_vent_cool), 6)
                        if total_vent_cool > 0
                        else 0.0
                    )

        logger.info(
            "temperature_bins_calculated",
            zone=zone_name or "whole_building",
            fahrenheit_bins_count=len(fahrenheit_bins),
            celsius_bins_count=len(celsius_bins),
            has_ventilation_data=bool(vent_heating_bins or vent_cooling_bins),
        )

        return {
            "fahrenheit": fahrenheit_bins,
            "celsius": celsius_bins,
            "ventilation_heating": vent_heating_bins,
            "ventilation_cooling": vent_cooling_bins,
        }

    except Exception as e:
        logger.error("temperature_binning_failed", error=str(e), exc_info=True)
        return {
            "fahrenheit": {},
            "celsius": {},
            "ventilation_heating": {},
            "ventilation_cooling": {},
        }


def extract_overall_metrics(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """
    Extract overall building metrics from SQL database for all RunPeriods.

    Returns:
        Dictionary with RunPeriod names as keys, each containing metrics dict:
        {
            "Annual": {"floor_area_m2": X, "total_site_energy_kwh_yr": Y, ...},
            "Winter": {...},
            ...
        }
    """
    try:
        # Detect all RunPeriods
        run_periods = detect_run_periods(conn)

        all_metrics: dict[str, dict[str, Any]] = {}

        for run_period_name in run_periods:
            metrics: dict[str, Any] = {}

            # Query 1: Get building floor area (m²)
            # Note: Floor area is typically the same across RunPeriods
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
            # TODO: This may need to be filtered by RunPeriod if tabular data is per-period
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

            all_metrics[run_period_name] = metrics

            logger.info("metrics_extracted_for_period", run_period=run_period_name, **metrics)

        return all_metrics

    except Exception as e:
        logger.error("metrics_extraction_failed", error=str(e), exc_info=True)
        return {}


def calculate_zone_eui(demand_bins: dict[str, Any], floor_area_m2: float) -> float:
    """
    Calculate zone EUI from demand bins and floor area.

    Args:
        demand_bins: Temperature-binned energy data (contains heating_kwh and cooling_kwh)
        floor_area_m2: Zone floor area in square meters

    Returns:
        Energy Use Intensity in kWh/m²/yr (0.0 if cannot be calculated)
    """
    if floor_area_m2 <= 0:
        return 0.0

    total_energy_kwh = 0.0

    # Sum energy from Fahrenheit bins (arbitrary choice - could use Celsius)
    fahrenheit_bins = demand_bins.get("fahrenheit", {})
    for bin_data in fahrenheit_bins.values():
        total_energy_kwh += bin_data.get("heating_kwh", 0.0)
        total_energy_kwh += bin_data.get("cooling_kwh", 0.0)

    # Calculate EUI
    eui = total_energy_kwh / floor_area_m2

    # Convert to native Python float (values may be numpy.float64 from pandas)
    return float(eui)


def extract_zone_results(
    conn: sqlite3.Connection,
    progress_callback: Callable[[float, str], None] | None = None,
) -> list[dict[str, Any]]:
    """
    Extract zone-level thermal performance metrics for all RunPeriods.

    Args:
        conn: SQLite database connection
        progress_callback: Optional callback(percent, message) for progress updates

    Returns list of zone results, with each result containing:
    - run_period_name: Name of the RunPeriod this result belongs to
    - zone_type: core, perimeter, or building (whole-building aggregate)
    - zone_name: Name of the zone
    - peak_heat_w, peak_cool_w: Peak heating/cooling loads
    - eui_kwh_per_m2_per_year: Energy Use Intensity
    - monthly_eflh: Monthly equivalent full-load hours
    - demand_bins: Temperature-binned energy (Fahrenheit and Celsius)
    """
    try:
        # Detect all RunPeriods in the simulation
        run_periods = detect_run_periods(conn)

        # Get zone floor areas from Zones table
        zones_query = "SELECT ZoneName, FloorArea FROM Zones"
        zones_df = pd.read_sql_query(zones_query, conn)
        zone_areas = dict(zip(zones_df["ZoneName"], zones_df["FloorArea"], strict=True))

        # Get zone types (core vs perimeter) based on exterior walls
        zone_types = get_zone_types(conn)

        all_zone_results = []

        for period_idx, run_period_name in enumerate(run_periods):
            if progress_callback:
                # Allocate 95-98% for zone processing
                progress = 95 + (period_idx / len(run_periods)) * 3
                progress_callback(progress, f"Processing {run_period_name}...")

            logger.info("processing_run_period", name=run_period_name)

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

            zones_for_period = []
            total_zones = len(all_zones)

            for zone_idx, zone_name in enumerate(all_zones):
                # Ensure zone_name is a string
                zone_name_str = zone_name if isinstance(zone_name, str) else str(zone_name)

                # Report progress for individual zone processing
                if progress_callback:
                    # Allocate progress within the run period's range (95-98% total)
                    base_progress = 95 + (period_idx / len(run_periods)) * 3
                    zone_progress = (
                        base_progress + (zone_idx / (total_zones * len(run_periods))) * 3
                    )
                    progress_callback(
                        zone_progress,
                        f"Processing {run_period_name}: {zone_name_str} ({zone_idx + 1}/{total_zones})",
                    )

                # Determine zone type from SQL lookup (based on exterior walls)
                zone_type: ZoneType = zone_types.get(zone_name_str, "perimeter")

                zone_data = {
                    "run_period_name": run_period_name,
                    "zone_type": zone_type,
                    "zone_name": zone_name_str,
                    "design_peak_heat_w": 0.0,
                    "design_peak_cool_w": 0.0,
                    "coincident_peak_heat_w": 0.0,
                    "coincident_peak_cool_w": 0.0,
                    "eui_kwh_per_m2_per_year": 0.0,
                    "demand_bins": {},
                    "monthly_eflh": {},
                }

                # Extract design cooling load from HVAC sizing (prefer User Design Load, fallback to Calculated)
                zone_cooling = cooling_df[cooling_df["ZoneName"] == zone_name]
                if not zone_cooling.empty:
                    user_load = zone_cooling[zone_cooling["ColumnName"] == "User Design Load"]
                    if not user_load.empty:
                        zone_data["design_peak_cool_w"] = float(user_load["Value"].iloc[0])
                    else:
                        calc_load = zone_cooling[
                            zone_cooling["ColumnName"] == "Calculated Design Load"
                        ]
                        if not calc_load.empty:
                            zone_data["design_peak_cool_w"] = float(calc_load["Value"].iloc[0])

                # Extract design heating load from HVAC sizing (prefer User Design Load, fallback to Calculated)
                zone_heating = heating_df[heating_df["ZoneName"] == zone_name]
                if not zone_heating.empty:
                    user_load = zone_heating[zone_heating["ColumnName"] == "User Design Load"]
                    if not user_load.empty:
                        zone_data["design_peak_heat_w"] = float(user_load["Value"].iloc[0])
                    else:
                        calc_load = zone_heating[
                            zone_heating["ColumnName"] == "Calculated Design Load"
                        ]
                        if not calc_load.empty:
                            zone_data["design_peak_heat_w"] = float(calc_load["Value"].iloc[0])

                # Calculate coincident peaks from timeseries for this zone
                coincident_heat, coincident_cool = calculate_coincident_peaks(
                    conn, run_period_name, zone_name_str
                )
                zone_data["coincident_peak_heat_w"] = coincident_heat
                zone_data["coincident_peak_cool_w"] = coincident_cool

                # Calculate monthly EFLH for this zone
                zone_data["monthly_eflh"] = calculate_monthly_eflh(
                    conn, run_period_name, zone_name_str
                )

                # Calculate temperature bins for this zone
                zone_data["demand_bins"] = calculate_temperature_bins(
                    conn, run_period_name, zone_name_str
                )

                # Calculate EUI for this zone
                zone_floor_area = zone_areas.get(zone_name_str, 0.0)
                zone_data["eui_kwh_per_m2_per_year"] = calculate_zone_eui(
                    zone_data["demand_bins"], zone_floor_area
                )

                zones_for_period.append(zone_data)

            # Add whole-building aggregate record
            if zones_for_period:
                if progress_callback:
                    # Report progress for whole-building aggregation (98-99%)
                    agg_progress = 98 + (period_idx / len(run_periods))
                    progress_callback(
                        agg_progress,
                        f"Calculating whole-building aggregate for {run_period_name}...",
                    )

                # Calculate whole-building demand bins and EUI
                building_demand_bins = calculate_temperature_bins(
                    conn, run_period_name, zone_name=None
                )

                # Get total building floor area
                total_building_area = sum(zone_areas.values())

                # Calculate whole-building coincident peaks from timeseries
                building_coincident_heat, building_coincident_cool = calculate_coincident_peaks(
                    conn, run_period_name, zone_name=None
                )

                # Sum individual zone design peaks (non-coincident)
                building_design_heat = sum(z["design_peak_heat_w"] for z in zones_for_period)
                building_design_cool = sum(z["design_peak_cool_w"] for z in zones_for_period)

                building_data = {
                    "run_period_name": run_period_name,
                    "zone_type": "building",
                    "zone_name": "WHOLE_BUILDING",
                    # Design peaks (sum of individual zone design peaks - overestimated)
                    "design_peak_heat_w": building_design_heat,
                    "design_peak_cool_w": building_design_cool,
                    # Coincident peaks (calculated from timeseries - accurate concurrent peak)
                    "coincident_peak_heat_w": building_coincident_heat,
                    "coincident_peak_cool_w": building_coincident_cool,
                    "eui_kwh_per_m2_per_year": calculate_zone_eui(
                        building_demand_bins, total_building_area
                    ),
                    "monthly_eflh": calculate_monthly_eflh(conn, run_period_name, zone_name=None),
                    "demand_bins": building_demand_bins,
                }

                zones_for_period.append(building_data)

            all_zone_results.extend(zones_for_period)

        logger.info(
            "zone_results_extracted",
            total_results=len(all_zone_results),
            run_periods=len(run_periods),
        )

        return all_zone_results

    except Exception as e:
        logger.error("zone_extraction_failed", error=str(e), exc_info=True)
        return []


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
        energy_vars = dict_df[dict_df["Name"].str.contains("Electricity", case=False, na=False)]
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
            "energy_consumption": [],
            "zone_temperatures": {},
            "heating_loads": {},
            "cooling_loads": {},
        }

        # Extract energy consumption timeseries
        if not energy_vars.empty:
            energy_idx = int(energy_vars["ReportDataDictionaryIndex"].iloc[0])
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
            energy_df = pd.read_sql_query(energy_query, conn, params=(energy_idx, env_period_idx))
            timeseries_data["timestamps"] = energy_df["Timestamp"].tolist()
            timeseries_data["energy_consumption"] = energy_df["Value"].tolist()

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
            energy_points=len(timeseries_data["energy_consumption"]),
            zones=len(timeseries_data["zone_temperatures"]),
        )

        return timeseries_data

    except Exception as e:
        logger.error("timeseries_parsing_failed", error=str(e), exc_info=True)
        return {}
