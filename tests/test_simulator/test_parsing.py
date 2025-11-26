"""Tests for parsing module - demand bins and RunPeriod support."""

import sqlite3
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from simulator.parsing import (
    calculate_coincident_peaks,
    calculate_monthly_eflh,
    calculate_temperature_bins,
    detect_run_periods,
    extract_overall_metrics,
    extract_zone_results,
)


@pytest.fixture
def mock_db_connection() -> MagicMock:
    """Create a mock SQLite connection for testing."""
    conn = MagicMock(spec=sqlite3.Connection)
    return conn


class TestDetectRunPeriods:
    """Test RunPeriod detection from EnergyPlus SQL database."""

    def test_detect_single_run_period(self, mock_db_connection: MagicMock) -> None:
        """Test detection of a single RunPeriod."""
        # Mock table existence check
        table_df = pd.DataFrame({"name": ["EnvironmentPeriods"]})

        # Mock RunPeriod query result
        periods_df = pd.DataFrame({"EnvironmentName": ["Annual"], "EnvironmentType": [3]})

        with patch("simulator.parsing.pd.read_sql_query") as mock_query:
            mock_query.side_effect = [table_df, periods_df]

            result = detect_run_periods(mock_db_connection)

            assert result == ["Annual"]
            assert mock_query.call_count == 2

    def test_detect_multiple_run_periods(self, mock_db_connection: MagicMock) -> None:
        """Test detection of multiple RunPeriods."""
        table_df = pd.DataFrame({"name": ["EnvironmentPeriods"]})
        periods_df = pd.DataFrame(
            {
                "EnvironmentName": ["Annual", "Winter", "Summer"],
                "EnvironmentType": [3, 3, 3],
            }
        )

        with patch("simulator.parsing.pd.read_sql_query") as mock_query:
            mock_query.side_effect = [table_df, periods_df]

            result = detect_run_periods(mock_db_connection)

            assert result == ["Annual", "Winter", "Summer"]
            assert len(result) == 3

    def test_no_environment_periods_table(self, mock_db_connection: MagicMock) -> None:
        """Test fallback when EnvironmentPeriods table doesn't exist."""
        empty_df = pd.DataFrame()

        with patch("simulator.parsing.pd.read_sql_query", return_value=empty_df):
            result = detect_run_periods(mock_db_connection)

            assert result == ["Annual"]

    def test_no_run_periods_found(self, mock_db_connection: MagicMock) -> None:
        """Test fallback when no RunPeriods are found."""
        table_df = pd.DataFrame({"name": ["EnvironmentPeriods"]})
        empty_periods = pd.DataFrame()

        with patch("simulator.parsing.pd.read_sql_query") as mock_query:
            mock_query.side_effect = [table_df, empty_periods]

            result = detect_run_periods(mock_db_connection)

            assert result == ["Annual"]


class TestCalculateMonthlyEFLH:
    """Test monthly Equivalent Full-Load Hours calculation."""

    def test_calculate_monthly_eflh_whole_building(self, mock_db_connection: MagicMock) -> None:
        """Test EFLH calculation for whole building."""
        # Mock environment period lookup
        env_df = pd.DataFrame({"EnvironmentPeriodIndex": [1]})

        # Mock heating and cooling variable indices (2 indices each for whole building)
        heating_vars_df = pd.DataFrame(
            {"ReportDataDictionaryIndex": [101, 102], "KeyValue": ["ZONE1", "ZONE2"]}
        )
        cooling_vars_df = pd.DataFrame(
            {"ReportDataDictionaryIndex": [201, 202], "KeyValue": ["ZONE1", "ZONE2"]}
        )

        # Mock batched heating data (needs TimeIndex and Month columns)
        # Simulate 36 timesteps per month for 12 months
        heating_data = pd.DataFrame(
            {
                "Value": [5000, 6000, 5500] * 144,  # 3 values repeated = 432 total
                "TimeIndex": list(range(1, 433)),  # Unique time indices 1-432
                "Month": [i for i in range(1, 13) for _ in range(36)],  # Month 1-12, 36 times each
            }
        )

        # Mock batched cooling data
        cooling_data = pd.DataFrame(
            {
                "Value": [0, 0, 0] * 144,
                "TimeIndex": list(range(1, 433)),
                "Month": [i for i in range(1, 13) for _ in range(36)],
            }
        )

        with patch("simulator.parsing.pd.read_sql_query") as mock_query:
            # Setup mock to return appropriate data for each query
            # 3 initial queries + 2 batched queries (heating + cooling)
            mock_query.side_effect = [
                env_df,  # Environment period lookup
                heating_vars_df,  # Heating variables
                cooling_vars_df,  # Cooling variables
                heating_data,  # Batched heating query
                cooling_data,  # Batched cooling query
            ]

            result = calculate_monthly_eflh(mock_db_connection, "Annual", zone_name=None)

            assert "january" in result
            assert "heating_eflh" in result["january"]
            assert "cooling_eflh" in result["january"]
            assert isinstance(result["january"]["heating_eflh"], float)

    def test_calculate_monthly_eflh_specific_zone(self, mock_db_connection: MagicMock) -> None:
        """Test EFLH calculation for a specific zone."""
        env_df = pd.DataFrame({"EnvironmentPeriodIndex": [1]})
        heating_vars_df = pd.DataFrame({"ReportDataDictionaryIndex": [101]})
        cooling_vars_df = pd.DataFrame({"ReportDataDictionaryIndex": [201]})

        # Mock batched heating data for specific zone
        heating_data = pd.DataFrame(
            {
                "Value": [3000] * 12,  # One value per month
                "TimeIndex": list(range(1, 13)),
                "Month": list(range(1, 13)),
            }
        )
        cooling_data = pd.DataFrame(
            {
                "Value": [0] * 12,
                "TimeIndex": list(range(1, 13)),
                "Month": list(range(1, 13)),
            }
        )

        with patch("simulator.parsing.pd.read_sql_query") as mock_query:
            mock_query.side_effect = [
                env_df,
                heating_vars_df,
                cooling_vars_df,
                heating_data,
                cooling_data,
            ]

            result = calculate_monthly_eflh(mock_db_connection, "Annual", zone_name="WEST ZONE")

            assert "january" in result
            assert len(result) == 12  # All months

    def test_run_period_not_found(self, mock_db_connection: MagicMock) -> None:
        """Test handling when RunPeriod is not found."""
        empty_df = pd.DataFrame()

        with patch("simulator.parsing.pd.read_sql_query", return_value=empty_df):
            result = calculate_monthly_eflh(mock_db_connection, "NonExistent", zone_name=None)

            assert result == {}


class TestCalculateTemperatureBins:
    """Test temperature binning functionality."""

    def test_temperature_bins_fahrenheit_and_celsius(self, mock_db_connection: MagicMock) -> None:
        """Test that both Fahrenheit and Celsius bins are created."""
        env_df = pd.DataFrame({"EnvironmentPeriodIndex": [1]})
        temp_var_df = pd.DataFrame({"ReportDataDictionaryIndex": [1]})
        heating_vars_df = pd.DataFrame({"ReportDataDictionaryIndex": [101]})
        cooling_vars_df = pd.DataFrame({"ReportDataDictionaryIndex": [201]})

        # Timeseries data with outdoor temps
        timeseries_df = pd.DataFrame(
            {
                "TimeIndex": [1, 2, 3, 4, 5],
                "OutdoorTemp": [0, 5, 10, 15, 20],  # Celsius
                "Month": [1, 1, 1, 1, 1],
                "Day": [1, 1, 1, 1, 1],
                "Hour": [1, 2, 3, 4, 5],
            }
        )

        # Heating and cooling loads
        heating_df = pd.DataFrame(
            {"TimeIndex": [1, 2, 3, 4, 5], "Value": [5000, 4000, 3000, 2000, 1000]}
        )
        cooling_df = pd.DataFrame({"TimeIndex": [1, 2, 3, 4, 5], "Value": [0, 0, 1000, 2000, 3000]})

        with patch("simulator.parsing.pd.read_sql_query") as mock_query:
            mock_query.side_effect = [
                env_df,
                temp_var_df,
                heating_vars_df,
                cooling_vars_df,
                timeseries_df,
                heating_df,
                cooling_df,
            ]

            result = calculate_temperature_bins(mock_db_connection, "Annual", zone_name=None)

            assert "fahrenheit" in result
            assert "celsius" in result
            assert isinstance(result["fahrenheit"], dict)
            assert isinstance(result["celsius"], dict)

    def test_temperature_bins_energy_values(self, mock_db_connection: MagicMock) -> None:
        """Test that temperature bins contain heating_kwh and cooling_kwh."""
        env_df = pd.DataFrame({"EnvironmentPeriodIndex": [1]})
        temp_var_df = pd.DataFrame({"ReportDataDictionaryIndex": [1]})
        heating_vars_df = pd.DataFrame({"ReportDataDictionaryIndex": [101]})
        cooling_vars_df = pd.DataFrame({"ReportDataDictionaryIndex": [201]})

        timeseries_df = pd.DataFrame(
            {
                "TimeIndex": [1, 2, 3],
                "OutdoorTemp": [5, 10, 15],
                "Month": [1, 1, 1],
                "Day": [1, 1, 1],
                "Hour": [1, 2, 3],
            }
        )

        heating_df = pd.DataFrame({"TimeIndex": [1, 2, 3], "Value": [3000, 2000, 1000]})
        cooling_df = pd.DataFrame({"TimeIndex": [1, 2, 3], "Value": [0, 500, 1000]})

        with patch("simulator.parsing.pd.read_sql_query") as mock_query:
            mock_query.side_effect = [
                env_df,
                temp_var_df,
                heating_vars_df,
                cooling_vars_df,
                timeseries_df,
                heating_df,
                cooling_df,
            ]

            result = calculate_temperature_bins(mock_db_connection, "Annual", zone_name=None)

            # Check that bins have the right structure
            for _bin_key, values in result["celsius"].items():
                assert isinstance(values, dict)
                assert "heating_kwh" in values
                assert "cooling_kwh" in values
                assert isinstance(values["heating_kwh"], float)
                assert isinstance(values["cooling_kwh"], float)


class TestExtractOverallMetrics:
    """Test overall metrics extraction with RunPeriod support."""

    def test_extract_metrics_single_run_period(self, mock_db_connection: MagicMock) -> None:
        """Test extracting metrics for a single RunPeriod."""
        # Mock detect_run_periods
        with patch("simulator.parsing.detect_run_periods", return_value=["Annual"]):
            # Mock metric queries
            area_df = pd.DataFrame({"Value": [1000.0]})
            energy_df = pd.DataFrame({"Value": [50.0], "Units": ["GJ"]})
            eui_df = pd.DataFrame({"Value": [180.0]})

            with patch("simulator.parsing.pd.read_sql_query") as mock_query:
                mock_query.side_effect = [area_df, energy_df, eui_df]

                result = extract_overall_metrics(mock_db_connection)

                assert "Annual" in result
                assert "floor_area_m2" in result["Annual"]
                assert result["Annual"]["floor_area_m2"] == 1000.0
                assert "total_site_energy_kwh_yr" in result["Annual"]
                assert "total_eui_kwh_m2_yr" in result["Annual"]

    def test_extract_metrics_multiple_run_periods(self, mock_db_connection: MagicMock) -> None:
        """Test extracting metrics for multiple RunPeriods."""
        with patch("simulator.parsing.detect_run_periods", return_value=["Annual", "Winter"]):
            area_df = pd.DataFrame({"Value": [1000.0]})
            energy_df = pd.DataFrame({"Value": [50.0], "Units": ["GJ"]})
            eui_df = pd.DataFrame({"Value": [180.0]})

            with patch("simulator.parsing.pd.read_sql_query") as mock_query:
                # Return same data for both periods
                mock_query.side_effect = [area_df, energy_df, eui_df] * 2

                result = extract_overall_metrics(mock_db_connection)

                assert "Annual" in result
                assert "Winter" in result
                assert len(result) == 2


class TestExtractZoneResults:
    """Test zone results extraction with demand bins and EFLH."""

    def test_extract_zone_results_with_new_fields(self, mock_db_connection: MagicMock) -> None:
        """Test that zone results include run_period_name, demand_bins, and monthly_eflh."""
        # Mock all the sub-functions
        with (
            patch("simulator.parsing.detect_run_periods", return_value=["Annual"]),
            patch(
                "simulator.parsing.get_zone_types",
                return_value={"WEST ZONE": "perimeter", "EAST ZONE": "core"},
            ),
            patch("simulator.parsing.calculate_monthly_eflh") as mock_eflh,
            patch("simulator.parsing.calculate_temperature_bins") as mock_bins,
        ):
            mock_eflh.return_value = {"january": {"heating_eflh": 100, "cooling_eflh": 50}}
            mock_bins.return_value = {
                "fahrenheit": {"32_to_41F": {"heating_kwh": 1000, "cooling_kwh": 0}},
                "celsius": {"0_to_5C": {"heating_kwh": 1000, "cooling_kwh": 0}},
            }

            # Mock Zones table query (for floor areas)
            zones_df = pd.DataFrame(
                {"ZoneName": ["WEST ZONE", "EAST ZONE"], "FloorArea": [500.0, 500.0]}
            )

            # Mock zone queries
            cooling_df = pd.DataFrame(
                {
                    "ZoneName": ["WEST ZONE"],
                    "ColumnName": ["Calculated Design Load"],
                    "Value": [5000],
                }
            )
            heating_df = pd.DataFrame(
                {
                    "ZoneName": ["WEST ZONE"],
                    "ColumnName": ["Calculated Design Load"],
                    "Value": [3000],
                }
            )

            with patch("simulator.parsing.pd.read_sql_query") as mock_query:
                mock_query.side_effect = [zones_df, cooling_df, heating_df]

                result = extract_zone_results(mock_db_connection)

                # Should have zone + whole-building record
                assert len(result) >= 1

                # Check zone record structure
                zone_record = result[0]
                assert "run_period_name" in zone_record
                assert "monthly_eflh" in zone_record
                assert "demand_bins" in zone_record
                assert "eui_kwh_per_m2_per_year" in zone_record
                assert zone_record["run_period_name"] == "Annual"
                # EUI should be calculated: 1000 kWh / 500 m² = 2.0 kWh/m²/yr
                assert zone_record["eui_kwh_per_m2_per_year"] == 2.0

                # Check whole-building record
                building_record = next(
                    (r for r in result if r.get("zone_type") == "building"), None
                )
                assert building_record is not None
                assert building_record["zone_name"] == "WHOLE_BUILDING"
                assert "eui_kwh_per_m2_per_year" in building_record
                # Whole building EUI: 1000 kWh (mocked) / 1000 m² (500 + 500) = 1.0 kWh/m²/yr
                assert building_record["eui_kwh_per_m2_per_year"] == 1.0


class TestCalculateCoincidentPeaks:
    """Test coincident peak calculation with in-memory SQLite database."""

    @pytest.fixture
    def energyplus_db(self) -> sqlite3.Connection:
        """Create in-memory SQLite database with EnergyPlus schema and synthetic data."""
        conn = sqlite3.connect(":memory:")
        cursor = conn.cursor()

        # Create EnvironmentPeriods table
        cursor.execute("""
            CREATE TABLE EnvironmentPeriods (
                EnvironmentPeriodIndex INTEGER PRIMARY KEY,
                EnvironmentName TEXT,
                EnvironmentType INTEGER
            )
        """)

        # Create ReportDataDictionary table
        cursor.execute("""
            CREATE TABLE ReportDataDictionary (
                ReportDataDictionaryIndex INTEGER PRIMARY KEY,
                Name TEXT,
                KeyValue TEXT,
                ReportingFrequency TEXT
            )
        """)

        # Create Time table
        cursor.execute("""
            CREATE TABLE Time (
                TimeIndex INTEGER PRIMARY KEY,
                EnvironmentPeriodIndex INTEGER,
                WarmupFlag INTEGER,
                Month INTEGER,
                Day INTEGER,
                Hour INTEGER
            )
        """)

        # Create ReportData table
        cursor.execute("""
            CREATE TABLE ReportData (
                ReportDataIndex INTEGER PRIMARY KEY AUTOINCREMENT,
                TimeIndex INTEGER,
                ReportDataDictionaryIndex INTEGER,
                Value REAL
            )
        """)

        conn.commit()
        return conn

    def _insert_run_period(self, conn: sqlite3.Connection, name: str, idx: int) -> None:
        """Helper to insert a run period."""
        cursor = conn.cursor()
        cursor.execute("INSERT INTO EnvironmentPeriods VALUES (?, ?, 3)", (idx, name))
        conn.commit()

    def _insert_variable(self, conn: sqlite3.Connection, idx: int, name: str, zone: str) -> None:
        """Helper to insert a variable definition."""
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO ReportDataDictionary VALUES (?, ?, ?, 'Hourly')",
            (idx, name, zone),
        )
        conn.commit()

    def _insert_timestep(
        self, conn: sqlite3.Connection, time_idx: int, env_idx: int, hour: int
    ) -> None:
        """Helper to insert a timestep."""
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO Time VALUES (?, ?, 0, 1, 1, ?)",
            (time_idx, env_idx, hour),
        )
        conn.commit()

    def _insert_data_point(
        self, conn: sqlite3.Connection, time_idx: int, var_idx: int, value: float
    ) -> None:
        """Helper to insert a data point."""
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO ReportData (TimeIndex, ReportDataDictionaryIndex, Value) VALUES (?, ?, ?)",
            (time_idx, var_idx, value),
        )
        conn.commit()

    def test_whole_building_coincident_peak(self, energyplus_db: sqlite3.Connection) -> None:
        """Test whole-building peak calculation with multiple zones."""
        # Setup: Create Annual run period
        self._insert_run_period(energyplus_db, "Annual", 1)

        # Create 2 zones with heating variables
        self._insert_variable(energyplus_db, 101, "Zone Air System Sensible Heating Rate", "ZONE1")
        self._insert_variable(energyplus_db, 102, "Zone Air System Sensible Heating Rate", "ZONE2")
        self._insert_variable(energyplus_db, 201, "Zone Air System Sensible Cooling Rate", "ZONE1")
        self._insert_variable(energyplus_db, 202, "Zone Air System Sensible Cooling Rate", "ZONE2")

        # Create 3 timesteps with different load patterns
        # Timestep 1: Zone1=5000W, Zone2=3000W -> Total=8000W
        # Timestep 2: Zone1=4000W, Zone2=6000W -> Total=10000W (COINCIDENT PEAK)
        # Timestep 3: Zone1=3000W, Zone2=2000W -> Total=5000W
        # Note: Individual peaks are 5000W and 6000W (sum=11000W), but coincident peak is 10000W
        for i in range(1, 4):
            self._insert_timestep(energyplus_db, i, 1, i)

        # Heating data
        self._insert_data_point(energyplus_db, 1, 101, 5000.0)  # Zone1, t1
        self._insert_data_point(energyplus_db, 1, 102, 3000.0)  # Zone2, t1
        self._insert_data_point(energyplus_db, 2, 101, 4000.0)  # Zone1, t2
        self._insert_data_point(energyplus_db, 2, 102, 6000.0)  # Zone2, t2 (zone peak)
        self._insert_data_point(energyplus_db, 3, 101, 3000.0)  # Zone1, t3
        self._insert_data_point(energyplus_db, 3, 102, 2000.0)  # Zone2, t3

        # Cooling data (smaller values)
        self._insert_data_point(energyplus_db, 1, 201, 1000.0)
        self._insert_data_point(energyplus_db, 1, 202, 500.0)
        self._insert_data_point(energyplus_db, 2, 201, 2000.0)
        self._insert_data_point(energyplus_db, 2, 202, 1500.0)  # Coincident peak = 3500W
        self._insert_data_point(energyplus_db, 3, 201, 800.0)
        self._insert_data_point(energyplus_db, 3, 202, 600.0)

        # Execute
        peak_heat, peak_cool = calculate_coincident_peaks(energyplus_db, "Annual", zone_name=None)

        # Verify coincident peak = max of summed loads (not sum of individual peaks)
        assert peak_heat == 10000.0  # Timestep 2: 4000 + 6000
        assert peak_cool == 3500.0  # Timestep 2: 2000 + 1500

        # Verify diversity factor: coincident < sum of individual zone peaks
        # Individual peaks would be: Zone1=5000W + Zone2=6000W = 11000W
        # Coincident peak = 10000W (9% diversity factor)
        assert peak_heat < 11000.0

    def test_single_zone_peak_calculation(self, energyplus_db: sqlite3.Connection) -> None:
        """Test peak calculation for a specific zone."""
        # Setup
        self._insert_run_period(energyplus_db, "Annual", 1)
        self._insert_variable(
            energyplus_db, 101, "Zone Air System Sensible Heating Rate", "WEST ZONE"
        )
        self._insert_variable(
            energyplus_db, 201, "Zone Air System Sensible Cooling Rate", "WEST ZONE"
        )

        # Create 3 timesteps with varying loads
        for i in range(1, 4):
            self._insert_timestep(energyplus_db, i, 1, i)

        self._insert_data_point(energyplus_db, 1, 101, 3000.0)
        self._insert_data_point(energyplus_db, 2, 101, 7500.0)  # Peak heating
        self._insert_data_point(energyplus_db, 3, 101, 4000.0)

        self._insert_data_point(energyplus_db, 1, 201, 2000.0)
        self._insert_data_point(energyplus_db, 2, 201, 1000.0)
        self._insert_data_point(energyplus_db, 3, 201, 5500.0)  # Peak cooling

        # Execute
        peak_heat, peak_cool = calculate_coincident_peaks(
            energyplus_db, "Annual", zone_name="WEST ZONE"
        )

        # Verify
        assert peak_heat == 7500.0
        assert peak_cool == 5500.0

    def test_diversity_factor_demonstration(self, energyplus_db: sqlite3.Connection) -> None:
        """Test that demonstrates diversity factor between design and coincident peaks."""
        # Setup: 3 zones where individual peaks occur at different times
        self._insert_run_period(energyplus_db, "Annual", 1)

        # Define 3 zones
        zones = ["NORTH", "SOUTH", "EAST"]
        for i, zone in enumerate(zones):
            self._insert_variable(
                energyplus_db, 100 + i, "Zone Air System Sensible Heating Rate", zone
            )

        # Create 3 timesteps - each zone peaks at a different time
        for i in range(1, 4):
            self._insert_timestep(energyplus_db, i, 1, i)

        # Zone loads (each zone peaks at different timestep)
        # NORTH peaks at t1: 10000W
        self._insert_data_point(energyplus_db, 1, 100, 10000.0)
        self._insert_data_point(energyplus_db, 2, 100, 2000.0)
        self._insert_data_point(energyplus_db, 3, 100, 3000.0)

        # SOUTH peaks at t2: 12000W
        self._insert_data_point(energyplus_db, 1, 101, 3000.0)
        self._insert_data_point(energyplus_db, 2, 101, 12000.0)
        self._insert_data_point(energyplus_db, 3, 101, 2000.0)

        # EAST peaks at t3: 8000W
        self._insert_data_point(energyplus_db, 1, 102, 2000.0)
        self._insert_data_point(energyplus_db, 2, 102, 3000.0)
        self._insert_data_point(energyplus_db, 3, 102, 8000.0)

        # Calculate individual zone peaks
        north_peak, _ = calculate_coincident_peaks(energyplus_db, "Annual", "NORTH")
        south_peak, _ = calculate_coincident_peaks(energyplus_db, "Annual", "SOUTH")
        east_peak, _ = calculate_coincident_peaks(energyplus_db, "Annual", "EAST")

        # Calculate whole-building coincident peak
        coincident_peak, _ = calculate_coincident_peaks(energyplus_db, "Annual", zone_name=None)

        # Verify individual peaks
        assert north_peak == 10000.0
        assert south_peak == 12000.0
        assert east_peak == 8000.0

        # Sum of individual peaks (design peak approach - WRONG for whole building)
        design_peak_sum = north_peak + south_peak + east_peak
        assert design_peak_sum == 30000.0

        # Coincident peak (correct concurrent peak)
        # Timestep loads: t1=15000, t2=17000 (MAX), t3=13000
        assert coincident_peak == 17000.0

        # Verify diversity factor: coincident should be significantly less than sum
        diversity_factor = (design_peak_sum - coincident_peak) / design_peak_sum
        assert diversity_factor > 0.40  # >40% reduction due to diversity
        assert coincident_peak < design_peak_sum

    def test_missing_run_period(self, energyplus_db: sqlite3.Connection) -> None:
        """Test handling of non-existent run period."""
        self._insert_run_period(energyplus_db, "Annual", 1)

        peak_heat, peak_cool = calculate_coincident_peaks(
            energyplus_db, "NonExistent", zone_name=None
        )

        assert peak_heat == 0.0
        assert peak_cool == 0.0

    def test_empty_heating_variables(self, energyplus_db: sqlite3.Connection) -> None:
        """Test handling when no heating variables exist."""
        self._insert_run_period(energyplus_db, "Annual", 1)
        # Don't insert any heating/cooling variables

        peak_heat, peak_cool = calculate_coincident_peaks(energyplus_db, "Annual", zone_name=None)

        assert peak_heat == 0.0
        assert peak_cool == 0.0

    def test_warmup_periods_excluded(self, energyplus_db: sqlite3.Connection) -> None:
        """Test that warmup periods are excluded from peak calculation."""
        self._insert_run_period(energyplus_db, "Annual", 1)
        self._insert_variable(energyplus_db, 101, "Zone Air System Sensible Heating Rate", "ZONE1")

        # Create timesteps with warmup flag
        cursor = energyplus_db.cursor()
        cursor.execute("INSERT INTO Time VALUES (1, 1, 1, 1, 1, 1)")  # Warmup
        cursor.execute("INSERT INTO Time VALUES (2, 1, 0, 1, 1, 2)")  # Not warmup
        energyplus_db.commit()

        # Insert data - warmup has higher value but should be excluded
        self._insert_data_point(energyplus_db, 1, 101, 99999.0)  # Should be ignored
        self._insert_data_point(energyplus_db, 2, 101, 5000.0)  # Actual peak

        peak_heat, _ = calculate_coincident_peaks(energyplus_db, "Annual", zone_name=None)

        # Should return 5000, not 99999 (warmup excluded)
        assert peak_heat == 5000.0

    def test_only_cooling_no_heating(self, energyplus_db: sqlite3.Connection) -> None:
        """Test case with cooling loads but no heating."""
        self._insert_run_period(energyplus_db, "Annual", 1)
        self._insert_variable(energyplus_db, 201, "Zone Air System Sensible Cooling Rate", "ZONE1")

        self._insert_timestep(energyplus_db, 1, 1, 1)
        self._insert_timestep(energyplus_db, 2, 1, 2)

        self._insert_data_point(energyplus_db, 1, 201, 3000.0)
        self._insert_data_point(energyplus_db, 2, 201, 4500.0)

        peak_heat, peak_cool = calculate_coincident_peaks(energyplus_db, "Annual", zone_name=None)

        assert peak_heat == 0.0
        assert peak_cool == 4500.0
