"""Tests for IDF validation module."""

from collections.abc import Generator
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from core.exceptions import SimulationError
from simulator.validation import (
    OutputVariableRequirement,
    check_variable_requirement,
    parse_output_variables,
    validate_and_raise,
    validate_idf_all_features,
    validate_idf_for_feature,
)


@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """Create a temporary directory for test files."""
    with TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def valid_idf_content() -> str:
    """IDF content with all required output variables."""
    return """
Version,24.1;

Building,
  Test Building,
  0.0,
  Suburbs,
  0.04,
  0.4,
  FullExterior,
  25,
  6;

Output:Variable,*,Site Outdoor Air Drybulb Temperature,Hourly;
Output:Variable,*,Zone Ideal Loads Zone Total Heating Energy Rate,Hourly;
Output:Variable,*,Zone Ideal Loads Zone Total Cooling Energy Rate,Hourly;

RunPeriod,
  Annual,
  1,
  1,
  12,
  31,
  UseWeatherFile,
  Yes,
  Yes,
  No,
  Yes,
  Yes;
"""


@pytest.fixture
def missing_outdoor_temp_idf() -> str:
    """IDF content missing outdoor temperature variable."""
    return """
Version,24.1;

Building,
  Test Building,
  0.0,
  Suburbs,
  0.04,
  0.4,
  FullExterior,
  25,
  6;

Output:Variable,*,Zone Ideal Loads Zone Total Heating Energy Rate,Hourly;
Output:Variable,*,Zone Ideal Loads Zone Total Cooling Energy Rate,Hourly;

RunPeriod,
  Annual,
  1,
  1,
  12,
  31,
  UseWeatherFile,
  Yes,
  Yes,
  No,
  Yes,
  Yes;
"""


@pytest.fixture
def missing_heating_idf() -> str:
    """IDF content missing heating variable."""
    return """
Version,24.1;

Building,
  Test Building,
  0.0,
  Suburbs,
  0.04,
  0.4,
  FullExterior,
  25,
  6;

Output:Variable,*,Site Outdoor Air Drybulb Temperature,Hourly;
Output:Variable,*,Zone Ideal Loads Zone Total Cooling Energy Rate,Hourly;

RunPeriod,
  Annual,
  1,
  1,
  12,
  31,
  UseWeatherFile,
  Yes,
  Yes,
  No,
  Yes,
  Yes;
"""


@pytest.fixture
def missing_all_variables_idf() -> str:
    """IDF content missing all required variables."""
    return """
Version,24.1;

Building,
  Test Building,
  0.0,
  Suburbs,
  0.04,
  0.4,
  FullExterior,
  25,
  6;

Output:Variable,*,Zone Mean Air Temperature,Hourly;

RunPeriod,
  Annual,
  1,
  1,
  12,
  31,
  UseWeatherFile,
  Yes,
  Yes,
  No,
  Yes,
  Yes;
"""


class TestParseOutputVariables:
    """Test parsing of Output:Variable statements from IDF."""

    def test_parse_valid_idf(self, valid_idf_content: str) -> None:
        """Test parsing IDF with output variables."""
        variables = parse_output_variables(valid_idf_content)

        assert len(variables) == 3
        assert "Site Outdoor Air Drybulb Temperature" in variables
        assert "Zone Ideal Loads Zone Total Heating Energy Rate" in variables
        assert "Zone Ideal Loads Zone Total Cooling Energy Rate" in variables

    def test_parse_empty_idf(self) -> None:
        """Test parsing IDF with no output variables."""
        idf_content = """
Version,24.1;

Building,
  Test Building,
  0.0,
  Suburbs,
  0.04,
  0.4,
  FullExterior,
  25,
  6;
"""
        variables = parse_output_variables(idf_content)
        assert len(variables) == 0

    def test_parse_case_insensitive(self) -> None:
        """Test that parsing is case-insensitive."""
        idf_content = """
output:variable,*,Site Outdoor Air Drybulb Temperature,hourly;
OUTPUT:VARIABLE,*,Zone Mean Air Temperature,HOURLY;
"""
        variables = parse_output_variables(idf_content)
        assert len(variables) == 2

    def test_parse_multiline_format(self) -> None:
        """Test parsing Output:Variable statements with different formatting."""
        idf_content = """
Output:Variable,
  *,
  Site Outdoor Air Drybulb Temperature,
  Hourly;

Output:Variable,  *,  Zone Mean Air Temperature,  Hourly;
"""
        variables = parse_output_variables(idf_content)
        assert len(variables) == 2


class TestCheckVariableRequirement:
    """Test checking if variable requirements are met."""

    def test_exact_match(self) -> None:
        """Test exact variable name match."""
        output_vars = ["Site Outdoor Air Drybulb Temperature", "Zone Mean Air Temperature"]
        requirement = OutputVariableRequirement(
            variable_name="Site Outdoor Air Drybulb Temperature",
            description="Outdoor temp",
            feature="test",
            error_code="TEST_001",
            example="",
        )

        assert check_variable_requirement(output_vars, requirement)

    def test_case_insensitive_match(self) -> None:
        """Test case-insensitive matching."""
        output_vars = ["SITE OUTDOOR AIR DRYBULB TEMPERATURE"]
        requirement = OutputVariableRequirement(
            variable_name="Site Outdoor Air Drybulb Temperature",
            description="Outdoor temp",
            feature="test",
            error_code="TEST_001",
            example="",
        )

        assert check_variable_requirement(output_vars, requirement)

    def test_heating_partial_match(self) -> None:
        """Test partial match for heating variables."""
        output_vars = ["Zone Ideal Loads Zone Total Heating Energy Rate"]
        requirement = OutputVariableRequirement(
            variable_name="Heating",
            description="Heating loads",
            feature="test",
            error_code="TEST_002",
            example="",
        )

        assert check_variable_requirement(output_vars, requirement)

    def test_cooling_partial_match(self) -> None:
        """Test partial match for cooling variables."""
        output_vars = ["Cooling Coil Total Cooling Rate"]
        requirement = OutputVariableRequirement(
            variable_name="Cooling",
            description="Cooling loads",
            feature="test",
            error_code="TEST_003",
            example="",
        )

        assert check_variable_requirement(output_vars, requirement)

    def test_no_match(self) -> None:
        """Test when requirement is not met."""
        output_vars = ["Zone Mean Air Temperature"]
        requirement = OutputVariableRequirement(
            variable_name="Site Outdoor Air Drybulb Temperature",
            description="Outdoor temp",
            feature="test",
            error_code="TEST_001",
            example="",
        )

        assert not check_variable_requirement(output_vars, requirement)

    def test_heating_without_rate_or_energy(self) -> None:
        """Test that heating variables must contain 'rate' or 'energy'."""
        output_vars = ["Zone Heating Setpoint Temperature"]
        requirement = OutputVariableRequirement(
            variable_name="Heating",
            description="Heating loads",
            feature="test",
            error_code="TEST_002",
            example="",
        )

        assert not check_variable_requirement(output_vars, requirement)


class TestValidateIdfForFeature:
    """Test IDF validation for specific features."""

    def test_validate_valid_idf(self, temp_dir: Path, valid_idf_content: str) -> None:
        """Test validation passes with all required variables."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(valid_idf_content)

        result = validate_idf_for_feature(idf_path, "temperature_bins")

        assert result.valid
        assert len(result.missing_variables) == 0
        assert result.error_message is None
        assert result.error_code is None

    def test_validate_missing_outdoor_temp(
        self, temp_dir: Path, missing_outdoor_temp_idf: str
    ) -> None:
        """Test validation fails when outdoor temperature is missing."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_outdoor_temp_idf)

        result = validate_idf_for_feature(idf_path, "temperature_bins")

        assert not result.valid
        assert len(result.missing_variables) == 1
        assert result.missing_variables[0].error_code == "MISSING_OUTDOOR_TEMP"
        assert result.error_code is not None
        assert "MISSING_OUTDOOR_TEMP" in result.error_code
        assert result.error_message is not None
        assert "Site Outdoor Air Drybulb Temperature" in result.error_message

    def test_validate_missing_heating(self, temp_dir: Path, missing_heating_idf: str) -> None:
        """Test validation fails when heating variable is missing."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_heating_idf)

        result = validate_idf_for_feature(idf_path, "temperature_bins")

        assert not result.valid
        assert len(result.missing_variables) == 1
        assert result.missing_variables[0].error_code == "MISSING_HEATING_LOADS"
        assert result.error_code is not None
        assert "MISSING_HEATING_LOADS" in result.error_code

    def test_validate_missing_all(self, temp_dir: Path, missing_all_variables_idf: str) -> None:
        """Test validation fails when all variables are missing."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_all_variables_idf)

        result = validate_idf_for_feature(idf_path, "temperature_bins")

        assert not result.valid
        assert len(result.missing_variables) == 3
        assert result.error_code is not None
        error_codes = result.error_code.split(",")
        assert "MISSING_OUTDOOR_TEMP" in error_codes
        assert "MISSING_HEATING_LOADS" in error_codes
        assert "MISSING_COOLING_LOADS" in error_codes

    def test_validate_nonexistent_file(self, temp_dir: Path) -> None:
        """Test validation raises error for nonexistent file."""
        idf_path = temp_dir / "nonexistent.idf"

        with pytest.raises(FileNotFoundError):
            validate_idf_for_feature(idf_path, "temperature_bins")


class TestValidateIdfAllFeatures:
    """Test IDF validation for all features."""

    def test_validate_all_features_valid(self, temp_dir: Path, valid_idf_content: str) -> None:
        """Test validation passes for all features."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(valid_idf_content)

        result = validate_idf_all_features(idf_path)

        assert result.valid
        assert len(result.missing_variables) == 0

    def test_validate_all_features_missing(
        self, temp_dir: Path, missing_all_variables_idf: str
    ) -> None:
        """Test validation fails when variables are missing."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_all_variables_idf)

        result = validate_idf_all_features(idf_path)

        assert not result.valid
        assert len(result.missing_variables) > 0
        assert result.error_message is not None
        assert "temperature_bins" in result.error_message


class TestValidateAndRaise:
    """Test validate_and_raise function."""

    def test_validate_and_raise_valid(self, temp_dir: Path, valid_idf_content: str) -> None:
        """Test that validate_and_raise does not raise for valid IDF."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(valid_idf_content)

        # Should not raise
        validate_and_raise(idf_path)

    def test_validate_and_raise_invalid(
        self, temp_dir: Path, missing_outdoor_temp_idf: str
    ) -> None:
        """Test that validate_and_raise raises SimulationError for invalid IDF."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_outdoor_temp_idf)

        with pytest.raises(SimulationError) as exc_info:
            validate_and_raise(idf_path)

        # Check error message contains error code
        assert "MISSING_OUTDOOR_TEMP" in str(exc_info.value)
        assert "Site Outdoor Air Drybulb Temperature" in str(exc_info.value)

    def test_validate_and_raise_feature_specific(
        self, temp_dir: Path, missing_heating_idf: str
    ) -> None:
        """Test validate_and_raise for specific feature."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_heating_idf)

        with pytest.raises(SimulationError) as exc_info:
            validate_and_raise(idf_path, feature="temperature_bins")

        assert "MISSING_HEATING_LOADS" in str(exc_info.value)
