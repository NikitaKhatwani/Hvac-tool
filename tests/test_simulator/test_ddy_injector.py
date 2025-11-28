"""Tests for DDY file injection into IDF files."""

from pathlib import Path

import pytest

from simulator.ddy_injector import (
    DDYInjectionError,
    DesignDaySelection,
    _extract_design_day_blocks,
    _extract_site_location,
    _remove_existing_design_days,
    _remove_existing_site_location,
    get_default_design_days,
    inject_design_days,
)

# Sample DDY content matching real EnergyPlus format
SAMPLE_DDY_CONTENT = """\
! Sample DDY file for testing

Site:Location,
  Boston-Logan Intl AP_MA_USA Design_Conditions,     !- Location Name
      42.37,     !- Latitude {N+ S-}
     -71.02,     !- Longitude {W- E+}
      -5.00,     !- Time Zone Relative to GMT {GMT+/-}
       6.00;     !- Elevation {m}

! Boston-Logan Intl AP_MA_USA Annual Heating 99.6%, MaxDB=-13.5C
SizingPeriod:DesignDay,
  Boston-Logan Intl AP Ann Htg 99.6% Condns DB,     !- Name
          1,      !- Month
         21,      !- Day of Month
  WinterDesignDay,!- Day Type
      -13.5,      !- Maximum Dry-Bulb Temperature {C}
        0.0,      !- Daily Dry-Bulb Temperature Range {C}
 DefaultMultipliers, !- Dry-Bulb Temperature Range Modifier Type
           ,      !- Dry-Bulb Temperature Range Modifier Day Schedule Name
    Wetbulb,      !- Humidity Condition Type
      -13.5,      !- Wetbulb at Maximum Dry-Bulb {C}
           ,      !- Humidity Indicating Day Schedule Name
           ,      !- Humidity Ratio at Maximum Dry-Bulb {kgWater/kgDryAir}
           ,      !- Enthalpy at Maximum Dry-Bulb {J/kg}
           ,      !- Daily Wet-Bulb Temperature Range {deltaC}
    101253.,      !- Barometric Pressure {Pa}
        7.2,      !- Wind Speed {m/s} design conditions vs. traditional 6.71 m/s (15 mph)
        300,      !- Wind Direction {Degrees; N=0, S=180}
         No,      !- Rain {Yes/No}
         No,      !- Snow on ground {Yes/No}
         No,      !- Daylight Savings Time Indicator
  ASHRAEClearSky, !- Solar Model Indicator
           ,      !- Beam Solar Day Schedule Name
           ,      !- Diffuse Solar Day Schedule Name
           ,      !- ASHRAE Clear Sky Optical Depth for Beam Irradiance (taub)
           ,      !- ASHRAE Clear Sky Optical Depth for Diffuse Irradiance (taud)
       0.00;      !- Clearness {0.0 to 1.1}

! Boston-Logan Intl AP_MA_USA Annual Heating 99%, MaxDB=-10.6C
SizingPeriod:DesignDay,
  Boston-Logan Intl AP Ann Htg 99% Condns DB,     !- Name
          1,      !- Month
         21,      !- Day of Month
  WinterDesignDay,!- Day Type
      -10.6,      !- Maximum Dry-Bulb Temperature {C}
        0.0,      !- Daily Dry-Bulb Temperature Range {C}
 DefaultMultipliers, !- Dry-Bulb Temperature Range Modifier Type
           ,      !- Dry-Bulb Temperature Range Modifier Day Schedule Name
    Wetbulb,      !- Humidity Condition Type
      -10.6,      !- Wetbulb at Maximum Dry-Bulb {C}
           ,      !- Humidity Indicating Day Schedule Name
           ,      !- Humidity Ratio at Maximum Dry-Bulb {kgWater/kgDryAir}
           ,      !- Enthalpy at Maximum Dry-Bulb {J/kg}
           ,      !- Daily Wet-Bulb Temperature Range {deltaC}
    101253.,      !- Barometric Pressure {Pa}
        7.2,      !- Wind Speed {m/s} design conditions vs. traditional 6.71 m/s (15 mph)
        300,      !- Wind Direction {Degrees; N=0, S=180}
         No,      !- Rain {Yes/No}
         No,      !- Snow on ground {Yes/No}
         No,      !- Daylight Savings Time Indicator
  ASHRAEClearSky, !- Solar Model Indicator
           ,      !- Beam Solar Day Schedule Name
           ,      !- Diffuse Solar Day Schedule Name
           ,      !- ASHRAE Clear Sky Optical Depth for Beam Irradiance (taub)
           ,      !- ASHRAE Clear Sky Optical Depth for Diffuse Irradiance (taud)
       0.00;      !- Clearness {0.0 to 1.1}

! Boston-Logan Intl AP_MA_USA Annual Cooling (DB=>MWB) 1%, MaxDB=32.7C MWB=22.9C
SizingPeriod:DesignDay,
  Boston-Logan Intl AP Ann Clg 1% Condns DB=>MWB,     !- Name
          7,      !- Month
         21,      !- Day of Month
  SummerDesignDay,!- Day Type
       32.7,      !- Maximum Dry-Bulb Temperature {C}
        9.0,      !- Daily Dry-Bulb Temperature Range {C}
 DefaultMultipliers, !- Dry-Bulb Temperature Range Modifier Type
           ,      !- Dry-Bulb Temperature Range Modifier Day Schedule Name
    Wetbulb,      !- Humidity Condition Type
       22.9,      !- Wetbulb at Maximum Dry-Bulb {C}
           ,      !- Humidity Indicating Day Schedule Name
           ,      !- Humidity Ratio at Maximum Dry-Bulb {kgWater/kgDryAir}
           ,      !- Enthalpy at Maximum Dry-Bulb {J/kg}
           ,      !- Daily Wet-Bulb Temperature Range {deltaC}
    101253.,      !- Barometric Pressure {Pa}
        5.2,      !- Wind Speed {m/s} design conditions vs. traditional 3.35 m/s (7.5 mph)
        270,      !- Wind Direction {Degrees; N=0, S=180}
         No,      !- Rain {Yes/No}
         No,      !- Snow on ground {Yes/No}
         No,      !- Daylight Savings Time Indicator
     ASHRAETau,   !- Solar Model Indicator
           ,      !- Beam Solar Day Schedule Name
           ,      !- Diffuse Solar Day Schedule Name
      0.455,      !- ASHRAE Clear Sky Optical Depth for Beam Irradiance (taub)
      2.050;      !- ASHRAE Clear Sky Optical Depth for Diffuse Irradiance (taud)
"""

SAMPLE_IDF_CONTENT = """\
Version,
  25.1;                    !- Version Identifier

Site:Location,
  Chicago Ohare Intl AP_IL_USA,     !- Location Name
      41.98,     !- Latitude {N+ S-}
     -87.92,     !- Longitude {W- E+}
      -6.00,     !- Time Zone Relative to GMT {GMT+/-}
     201.00;     !- Elevation {m}

SizingPeriod:DesignDay,
  CHICAGO Ann Htg 99.6% Condns DB,  !- Name
  1,                       !- Month
  21,                      !- Day of Month
  WinterDesignDay,         !- Day Type
  -20.6,                   !- Maximum Dry-Bulb Temperature {C}
  0.0,                     !- Daily Dry-Bulb Temperature Range {C}
  ,                        !- Dry-Bulb Temperature Range Modifier Type
  ,                        !- Dry-Bulb Temperature Range Modifier Day Schedule Name
  Wetbulb,                 !- Humidity Condition Type
  -20.6,                   !- Wetbulb at Maximum Dry-Bulb {C}
  ,                        !- Humidity Condition Day Schedule Name
  ,                        !- Humidity Ratio at Maximum Dry-Bulb {kgWater/kgDryAir}
  ,                        !- Enthalpy at Maximum Dry-Bulb {J/kg}
  ,                        !- Daily Wet-Bulb Temperature Range {deltaC}
  99063.,                  !- Barometric Pressure {Pa}
  4.9,                     !- Wind Speed {m/s}
  270,                     !- Wind Direction {deg}
  No,                      !- Rain Indicator
  No,                      !- Snow Indicator
  No,                      !- Daylight Saving Time Indicator
  ASHRAEClearSky,          !- Solar Model Indicator
  ,                        !- Beam Solar Day Schedule Name
  ,                        !- Diffuse Solar Day Schedule Name
  ,                        !- ASHRAE Clear Sky Beam (taub)
  ,                        !- ASHRAE Clear Sky Diffuse (taud)
  0.00;                    !- Sky Clearness

Building,
  Test Building,           !- Name
  0,                       !- North Axis {deg}
  City,                    !- Terrain
  0.04,                    !- Loads Convergence Tolerance Value
  0.4,                     !- Temperature Convergence Tolerance Value {deltaC}
  FullInteriorAndExterior, !- Solar Distribution
  25,                      !- Maximum Number of Warmup Days
  6;                       !- Minimum Number of Warmup Days
"""


class TestExtractDesignDayBlocks:
    """Test extraction of design day blocks from DDY content."""

    def test_extract_single_design_day(self) -> None:
        """Test extracting a single design day by condition type."""
        blocks = _extract_design_day_blocks(SAMPLE_DDY_CONTENT, ["Ann Htg 99% Condns DB"])

        assert len(blocks) == 1
        assert "Boston-Logan Intl AP Ann Htg 99% Condns DB" in blocks[0]
        assert "-10.6" in blocks[0]  # Temperature for 99% condition
        assert blocks[0].strip().endswith(";")

    def test_extract_multiple_design_days(self) -> None:
        """Test extracting multiple design days."""
        blocks = _extract_design_day_blocks(
            SAMPLE_DDY_CONTENT, ["Ann Htg 99% Condns DB", "Ann Clg 1% Condns DB=>MWB"]
        )

        assert len(blocks) == 2
        # Check heating block
        heating_block = [b for b in blocks if "Htg 99%" in b][0]
        assert "-10.6" in heating_block
        # Check cooling block
        cooling_block = [b for b in blocks if "Clg 1%" in b][0]
        assert "32.7" in cooling_block

    def test_extract_with_semicolon_in_comment(self) -> None:
        """Test that semicolons in comments don't truncate the block.

        This was a bug where {Degrees; N=0, S=180} would cause early termination.
        """
        blocks = _extract_design_day_blocks(SAMPLE_DDY_CONTENT, ["Ann Htg 99.6% Condns DB"])

        assert len(blocks) == 1
        block = blocks[0]
        # Should contain the full block including fields after Wind Direction
        # The semicolon in {Degrees; N=0, S=180} should NOT terminate the block
        assert "Wind Direction {Degrees; N=0, S=180}" in block
        assert "Rain {Yes/No}" in block
        assert "Snow on ground" in block
        assert "Daylight Savings Time Indicator" in block
        assert "Solar Model Indicator" in block
        # Block should end with the final field value (0.00 for clearness)
        assert block.strip().endswith("0.00;")

    def test_case_insensitive_matching(self) -> None:
        """Test that design day name matching is case-insensitive."""
        blocks_lower = _extract_design_day_blocks(SAMPLE_DDY_CONTENT, ["ann htg 99% condns db"])
        blocks_upper = _extract_design_day_blocks(SAMPLE_DDY_CONTENT, ["ANN HTG 99% CONDNS DB"])

        assert len(blocks_lower) == 1
        assert len(blocks_upper) == 1
        assert blocks_lower[0] == blocks_upper[0]

    def test_no_matching_design_days(self) -> None:
        """Test extraction when no design days match."""
        blocks = _extract_design_day_blocks(SAMPLE_DDY_CONTENT, ["Nonexistent Design Day"])

        assert len(blocks) == 0

    def test_empty_name_list(self) -> None:
        """Test extraction with empty name list."""
        blocks = _extract_design_day_blocks(SAMPLE_DDY_CONTENT, [])

        assert len(blocks) == 0

    def test_partial_name_match(self) -> None:
        """Test that partial name matches work (substring matching)."""
        # "Ann Htg" should match both 99% and 99.6% heating design days
        blocks = _extract_design_day_blocks(SAMPLE_DDY_CONTENT, ["Ann Htg"])

        assert len(blocks) == 2


class TestExtractSiteLocation:
    """Test extraction of Site:Location from DDY content."""

    def test_extract_site_location(self) -> None:
        """Test extracting Site:Location block."""
        location = _extract_site_location(SAMPLE_DDY_CONTENT)

        assert location is not None
        assert "Site:Location," in location
        assert "Boston-Logan" in location
        assert "42.37" in location
        assert location.strip().endswith(";")

    def test_no_site_location(self) -> None:
        """Test when DDY content has no Site:Location."""
        ddy_without_location = """\
SizingPeriod:DesignDay,
  Test Design Day,
  1,
  21,
  WinterDesignDay,
  -10.0;
"""
        location = _extract_site_location(ddy_without_location)

        assert location is None


class TestRemoveExistingDesignDays:
    """Test removal of existing design days from IDF content."""

    def test_remove_design_days(self) -> None:
        """Test removing existing SizingPeriod:DesignDay objects."""
        result = _remove_existing_design_days(SAMPLE_IDF_CONTENT)

        assert "SizingPeriod:DesignDay" not in result
        assert "CHICAGO Ann Htg" not in result
        # Other content should remain
        assert "Version," in result
        assert "Site:Location," in result
        assert "Building," in result

    def test_remove_multiple_design_days(self) -> None:
        """Test removing multiple design days."""
        idf_with_multiple = (
            SAMPLE_IDF_CONTENT
            + """
SizingPeriod:DesignDay,
  Another Design Day,
  7,
  21,
  SummerDesignDay,
  35.0;
"""
        )
        result = _remove_existing_design_days(idf_with_multiple)

        assert "SizingPeriod:DesignDay" not in result
        assert result.count("SizingPeriod:DesignDay") == 0

    def test_no_design_days_to_remove(self) -> None:
        """Test when IDF has no design days."""
        idf_no_design_days = """\
Version,
  25.1;

Building,
  Test;
"""
        result = _remove_existing_design_days(idf_no_design_days)

        assert "Version," in result
        assert "Building," in result


class TestRemoveExistingSiteLocation:
    """Test removal of existing Site:Location from IDF content."""

    def test_remove_site_location(self) -> None:
        """Test removing existing Site:Location."""
        result = _remove_existing_site_location(SAMPLE_IDF_CONTENT)

        assert "Site:Location," not in result
        assert "Chicago Ohare" not in result
        # Other content should remain
        assert "Version," in result
        assert "Building," in result

    def test_no_site_location_to_remove(self) -> None:
        """Test when IDF has no Site:Location."""
        idf_no_location = """\
Version,
  25.1;

Building,
  Test;
"""
        result = _remove_existing_site_location(idf_no_location)

        assert "Version," in result
        assert "Building," in result


class TestGetDefaultDesignDays:
    """Test default design day configuration."""

    def test_returns_design_day_selection(self) -> None:
        """Test that function returns a DesignDaySelection instance."""
        result = get_default_design_days()

        assert isinstance(result, DesignDaySelection)
        assert isinstance(result.heating, list)
        assert isinstance(result.cooling, list)

    def test_default_heating_design_day(self) -> None:
        """Test default heating design day."""
        result = get_default_design_days()

        assert len(result.heating) == 1
        assert "Ann Htg 99% Condns DB" in result.heating[0]

    def test_default_cooling_design_day(self) -> None:
        """Test default cooling design day."""
        result = get_default_design_days()

        assert len(result.cooling) == 1
        assert "Ann Clg 1% Condns DB=>MWB" in result.cooling[0]

    def test_all_names_property(self) -> None:
        """Test that all_names returns combined list."""
        result = get_default_design_days()

        assert len(result.all_names) == 2
        assert "Ann Htg 99% Condns DB" in result.all_names
        assert "Ann Clg 1% Condns DB=>MWB" in result.all_names


class TestInjectDesignDays:
    """Test full design day injection into IDF files."""

    def test_inject_design_days(self, tmp_path: Path) -> None:
        """Test injecting design days into an IDF file."""
        # Create temporary files
        idf_path = tmp_path / "test.idf"
        ddy_path = tmp_path / "test.ddy"

        idf_path.write_text(SAMPLE_IDF_CONTENT)
        ddy_path.write_text(SAMPLE_DDY_CONTENT)

        # Inject design days
        inject_design_days(
            idf_path=idf_path,
            ddy_path=ddy_path,
            heating_design_days=["Ann Htg 99% Condns DB"],
            cooling_design_days=["Ann Clg 1% Condns DB=>MWB"],
            update_site_location=True,
        )

        # Read result
        result = idf_path.read_text()

        # Old Chicago design day should be removed
        assert "CHICAGO Ann Htg" not in result
        # New Boston design days should be present
        assert "Boston-Logan Intl AP Ann Htg 99% Condns DB" in result
        assert "Boston-Logan Intl AP Ann Clg 1% Condns DB=>MWB" in result
        # Site location should be updated to Boston
        assert "Boston-Logan" in result
        assert "42.37" in result

    def test_inject_without_site_location_update(self, tmp_path: Path) -> None:
        """Test injection with site location update disabled."""
        idf_path = tmp_path / "test.idf"
        ddy_path = tmp_path / "test.ddy"

        idf_path.write_text(SAMPLE_IDF_CONTENT)
        ddy_path.write_text(SAMPLE_DDY_CONTENT)

        inject_design_days(
            idf_path=idf_path,
            ddy_path=ddy_path,
            heating_design_days=["Ann Htg 99% Condns DB"],
            cooling_design_days=[],
            update_site_location=False,
        )

        result = idf_path.read_text()

        # Design day should be injected
        assert "Boston-Logan Intl AP Ann Htg 99% Condns DB" in result
        # Original Chicago location should remain
        assert "Chicago Ohare" in result

    def test_inject_with_no_matching_design_days(self, tmp_path: Path) -> None:
        """Test injection when no design days match (should still work, just warn)."""
        idf_path = tmp_path / "test.idf"
        ddy_path = tmp_path / "test.ddy"

        idf_path.write_text(SAMPLE_IDF_CONTENT)
        ddy_path.write_text(SAMPLE_DDY_CONTENT)

        # This should not raise, but will log a warning
        inject_design_days(
            idf_path=idf_path,
            ddy_path=ddy_path,
            heating_design_days=["Nonexistent"],
            cooling_design_days=[],
            update_site_location=False,
        )

        result = idf_path.read_text()

        # Old design days should still be removed
        assert "CHICAGO Ann Htg" not in result
        # But no new ones injected
        assert "Boston-Logan" not in result

    def test_inject_file_not_found(self, tmp_path: Path) -> None:
        """Test that missing files raise DDYInjectionError."""
        idf_path = tmp_path / "nonexistent.idf"
        ddy_path = tmp_path / "nonexistent.ddy"

        with pytest.raises(DDYInjectionError):
            inject_design_days(
                idf_path=idf_path,
                ddy_path=ddy_path,
                heating_design_days=["Ann Htg 99% Condns DB"],
                cooling_design_days=[],
            )

    def test_inject_preserves_other_content(self, tmp_path: Path) -> None:
        """Test that injection preserves other IDF content."""
        idf_path = tmp_path / "test.idf"
        ddy_path = tmp_path / "test.ddy"

        idf_path.write_text(SAMPLE_IDF_CONTENT)
        ddy_path.write_text(SAMPLE_DDY_CONTENT)

        inject_design_days(
            idf_path=idf_path,
            ddy_path=ddy_path,
            heating_design_days=["Ann Htg 99% Condns DB"],
            cooling_design_days=[],
            update_site_location=False,
        )

        result = idf_path.read_text()

        # Building object should be preserved
        assert "Building," in result
        assert "Test Building" in result
        # Version should be preserved
        assert "Version," in result
        assert "25.1" in result
