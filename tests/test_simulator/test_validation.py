"""Tests for IDF validation module."""

from collections.abc import Generator
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from core.exceptions import SimulationError
from simulator.validation import (
    OutputSQLiteRequirement,
    OutputSQLiteValidator,
    OutputVariableRequirement,
    OutputVariableValidator,
    SimulationControlRequirement,
    SimulationControlValidator,
    validate_and_raise,
    validate_idf_all_features,
)


@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """Create a temporary directory for test files."""
    with TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def valid_idf_content() -> str:
    """IDF content with all required output variables, SQLite, and SimulationControl."""
    return """
Version,25.1;

Building,
  Test Building,
  0.0,
  Suburbs,
  0.04,
  0.4,
  FullExterior,
  25,
  6;

SimulationControl,
  Yes,  !- Do Zone Sizing Calculation
  Yes,  !- Do System Sizing Calculation
  Yes,  !- Do Plant Sizing Calculation
  Yes,  !- Run Simulation for Sizing Periods
  Yes,  !- Run Simulation for Weather File Run Periods
  No,   !- Do HVAC Sizing Simulation for Sizing Periods
  1;    !- Maximum Number of HVAC Sizing Simulation Passes

Output:Variable,*,Site Outdoor Air Drybulb Temperature,Hourly;
Output:Variable,*,Zone Air System Sensible Heating Rate,Hourly;
Output:Variable,*,Zone Air System Sensible Cooling Rate,Hourly;
Output:Variable,*,Zone Mechanical Ventilation Heating Load Increase Energy,Hourly;
Output:Variable,*,Zone Mechanical Ventilation Cooling Load Increase Energy,Hourly;
Output:Variable,*,Zone Thermostat Heating Setpoint Temperature,Hourly;
Output:Variable,*,Zone Thermostat Cooling Setpoint Temperature,Hourly;

Output:SQLite,
  SimpleAndTabular;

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
Version,25.1;

Building,
  Test Building,
  0.0,
  Suburbs,
  0.04,
  0.4,
  FullExterior,
  25,
  6;

Output:Variable,*,Zone Air System Sensible Heating Rate,Hourly;
Output:Variable,*,Zone Air System Sensible Cooling Rate,Hourly;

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
Version,25.1;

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
Output:Variable,*,Zone Air System Sensible Cooling Rate,Hourly;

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
Version,25.1;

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


@pytest.fixture
def invalid_sqlite_simple_idf() -> str:
    """IDF content with 'Simple' SQLite option instead of 'SimpleAndTabular'."""
    return """
Version,25.1;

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
Output:Variable,*,Zone Air System Sensible Heating Rate,Hourly;
Output:Variable,*,Zone Air System Sensible Cooling Rate,Hourly;
Output:Variable,*,Zone Mechanical Ventilation Heating Load Increase Energy,Hourly;
Output:Variable,*,Zone Mechanical Ventilation Cooling Load Increase Energy,Hourly;

Output:SQLite,
  Simple;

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
def missing_sqlite_idf() -> str:
    """IDF content missing Output:SQLite statement."""
    return """
Version,25.1;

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
Output:Variable,*,Zone Air System Sensible Heating Rate,Hourly;
Output:Variable,*,Zone Air System Sensible Cooling Rate,Hourly;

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
def invalid_sim_control_no_idf() -> str:
    """IDF content with SimulationControl field 5 = NO (invalid)."""
    return """
Version,25.1;

Building,
  Test Building,
  0.0,
  Suburbs,
  0.04,
  0.4,
  FullExterior,
  25,
  6;

SimulationControl,
  Yes,  !- Do Zone Sizing Calculation
  Yes,  !- Do System Sizing Calculation
  Yes,  !- Do Plant Sizing Calculation
  Yes,  !- Run Simulation for Sizing Periods
  NO,   !- Run Simulation for Weather File Run Periods
  No,   !- Do HVAC Sizing Simulation for Sizing Periods
  1;    !- Maximum Number of HVAC Sizing Simulation Passes

Output:Variable,*,Site Outdoor Air Drybulb Temperature,Hourly;
Output:Variable,*,Zone Air System Sensible Heating Rate,Hourly;
Output:Variable,*,Zone Air System Sensible Cooling Rate,Hourly;
Output:Variable,*,Zone Mechanical Ventilation Heating Load Increase Energy,Hourly;
Output:Variable,*,Zone Mechanical Ventilation Cooling Load Increase Energy,Hourly;
Output:Variable,*,Zone Thermostat Heating Setpoint Temperature,Hourly;
Output:Variable,*,Zone Thermostat Cooling Setpoint Temperature,Hourly;

Output:SQLite,
  SimpleAndTabular;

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
def missing_sim_control_idf() -> str:
    """IDF content missing SimulationControl object."""
    return """
Version,25.1;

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
Output:Variable,*,Zone Air System Sensible Heating Rate,Hourly;
Output:Variable,*,Zone Air System Sensible Cooling Rate,Hourly;
Output:Variable,*,Zone Mechanical Ventilation Heating Load Increase Energy,Hourly;
Output:Variable,*,Zone Mechanical Ventilation Cooling Load Increase Energy,Hourly;
Output:Variable,*,Zone Thermostat Heating Setpoint Temperature,Hourly;
Output:Variable,*,Zone Thermostat Cooling Setpoint Temperature,Hourly;

Output:SQLite,
  SimpleAndTabular;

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
        validator = OutputVariableValidator([])
        variables = validator.parse(valid_idf_content)

        assert len(variables) == 7
        assert "Site Outdoor Air Drybulb Temperature" in variables
        assert "Zone Air System Sensible Heating Rate" in variables
        assert "Zone Air System Sensible Cooling Rate" in variables
        assert "Zone Mechanical Ventilation Heating Load Increase Energy" in variables
        assert "Zone Mechanical Ventilation Cooling Load Increase Energy" in variables
        assert "Zone Thermostat Heating Setpoint Temperature" in variables
        assert "Zone Thermostat Cooling Setpoint Temperature" in variables

    def test_parse_empty_idf(self) -> None:
        """Test parsing IDF with no output variables."""
        idf_content = """
Version,25.1;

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
        validator = OutputVariableValidator([])
        variables = validator.parse(idf_content)
        assert len(variables) == 0

    def test_parse_case_insensitive(self) -> None:
        """Test that parsing is case-insensitive."""
        idf_content = """
output:variable,*,Site Outdoor Air Drybulb Temperature,hourly;
OUTPUT:VARIABLE,*,Zone Mean Air Temperature,HOURLY;
"""
        validator = OutputVariableValidator([])
        variables = validator.parse(idf_content)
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
        validator = OutputVariableValidator([])
        variables = validator.parse(idf_content)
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

        assert OutputVariableValidator._check_requirement(output_vars, requirement)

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

        assert OutputVariableValidator._check_requirement(output_vars, requirement)

    def test_heating_exact_match(self) -> None:
        """Test exact match for heating variables."""
        output_vars = ["Zone Air System Sensible Heating Rate"]
        requirement = OutputVariableRequirement(
            variable_name="Zone Air System Sensible Heating Rate",
            description="Heating loads",
            feature="test",
            error_code="TEST_002",
            example="",
        )

        assert OutputVariableValidator._check_requirement(output_vars, requirement)

    def test_cooling_exact_match(self) -> None:
        """Test exact match for cooling variables."""
        output_vars = ["Zone Air System Sensible Cooling Rate"]
        requirement = OutputVariableRequirement(
            variable_name="Zone Air System Sensible Cooling Rate",
            description="Cooling loads",
            feature="test",
            error_code="TEST_003",
            example="",
        )

        assert OutputVariableValidator._check_requirement(output_vars, requirement)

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

        assert not OutputVariableValidator._check_requirement(output_vars, requirement)

    def test_no_match_similar_name(self) -> None:
        """Test that similar but not exact variable names don't match."""
        output_vars = ["Zone Heating Setpoint Temperature"]
        requirement = OutputVariableRequirement(
            variable_name="Zone Air System Sensible Heating Rate",
            description="Heating loads",
            feature="test",
            error_code="TEST_002",
            example="",
        )

        assert not OutputVariableValidator._check_requirement(output_vars, requirement)


class TestValidateIdfAllFeatures:
    """Test IDF validation for all features."""

    def test_validate_all_features_valid(self, temp_dir: Path, valid_idf_content: str) -> None:
        """Test validation passes for all features."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(valid_idf_content)

        result = validate_idf_all_features(idf_path)

        assert result.valid
        assert len(result.errors) == 0

    def test_validate_all_features_missing(
        self, temp_dir: Path, missing_all_variables_idf: str
    ) -> None:
        """Test validation fails when variables are missing."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_all_variables_idf)

        result = validate_idf_all_features(idf_path)

        assert not result.valid
        assert len(result.errors) > 0
        assert result.error_message is not None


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

    def test_validate_and_raise_all_features(
        self, temp_dir: Path, missing_heating_idf: str
    ) -> None:
        """Test validate_and_raise validates all features."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_heating_idf)

        with pytest.raises(SimulationError) as exc_info:
            validate_and_raise(idf_path)

        assert "MISSING_HEATING_LOADS" in str(exc_info.value)


class TestParseOutputSQLite:
    """Test parsing of Output:SQLite statement from IDF."""

    def test_parse_simpleandtabular(self) -> None:
        """Test parsing Output:SQLite with SimpleAndTabular option."""
        idf_content = """
Output:SQLite,
  SimpleAndTabular;
"""
        requirement = OutputSQLiteRequirement(
            required_option="SimpleAndTabular",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = OutputSQLiteValidator(requirement)
        option = validator.parse(idf_content)
        assert option == "SimpleAndTabular"

    def test_parse_simple(self) -> None:
        """Test parsing Output:SQLite with Simple option."""
        idf_content = """
Output:SQLite,
  Simple;
"""
        requirement = OutputSQLiteRequirement(
            required_option="SimpleAndTabular",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = OutputSQLiteValidator(requirement)
        option = validator.parse(idf_content)
        assert option == "Simple"

    def test_parse_case_insensitive(self) -> None:
        """Test that parsing is case-insensitive."""
        idf_content = """
output:sqlite,
  SimpleAndTabular;
"""
        requirement = OutputSQLiteRequirement(
            required_option="SimpleAndTabular",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = OutputSQLiteValidator(requirement)
        option = validator.parse(idf_content)
        assert option == "SimpleAndTabular"

    def test_parse_compact_format(self) -> None:
        """Test parsing compact format."""
        idf_content = "Output:SQLite, SimpleAndTabular;"
        requirement = OutputSQLiteRequirement(
            required_option="SimpleAndTabular",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = OutputSQLiteValidator(requirement)
        option = validator.parse(idf_content)
        assert option == "SimpleAndTabular"

    def test_parse_missing_sqlite(self) -> None:
        """Test parsing IDF without Output:SQLite statement."""
        idf_content = """
Version,25.1;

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
        requirement = OutputSQLiteRequirement(
            required_option="SimpleAndTabular",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = OutputSQLiteValidator(requirement)
        option = validator.parse(idf_content)
        assert option is None


class TestCheckSQLiteRequirement:
    """Test checking if SQLite requirement is met."""

    def test_valid_option(self) -> None:
        """Test validation passes with correct option."""
        requirement = OutputSQLiteRequirement(
            required_option="SimpleAndTabular",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = OutputSQLiteValidator(requirement)
        errors = validator.validate("SimpleAndTabular")
        assert len(errors) == 0

    def test_valid_option_case_insensitive(self) -> None:
        """Test case-insensitive validation."""
        requirement = OutputSQLiteRequirement(
            required_option="SimpleAndTabular",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = OutputSQLiteValidator(requirement)
        assert len(validator.validate("simpleandtabular")) == 0
        assert len(validator.validate("SIMPLEANDTABULAR")) == 0

    def test_invalid_option(self) -> None:
        """Test validation fails with incorrect option."""
        requirement = OutputSQLiteRequirement(
            required_option="SimpleAndTabular",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = OutputSQLiteValidator(requirement)
        errors = validator.validate("Simple")
        assert len(errors) > 0

    def test_missing_option(self) -> None:
        """Test validation fails when option is None."""
        requirement = OutputSQLiteRequirement(
            required_option="SimpleAndTabular",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = OutputSQLiteValidator(requirement)
        errors = validator.validate(None)
        assert len(errors) > 0


class TestValidateAllFeaturesWithSQLite:
    """Test IDF validation including SQLite requirement."""

    def test_valid_idf_with_sqlite(self, temp_dir: Path, valid_idf_content: str) -> None:
        """Test validation passes with correct SQLite option."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(valid_idf_content)

        result = validate_idf_all_features(idf_path)

        assert result.valid
        assert len(result.errors) == 0
        assert result.error_message is None

    def test_invalid_sqlite_simple(self, temp_dir: Path, invalid_sqlite_simple_idf: str) -> None:
        """Test validation fails with 'Simple' SQLite option."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(invalid_sqlite_simple_idf)

        result = validate_idf_all_features(idf_path)

        assert not result.valid
        assert "INVALID_SQLITE_OPTION" in (result.error_code or "")
        assert result.error_message is not None
        assert "Simple" in result.error_message
        assert "SimpleAndTabular" in result.error_message

    def test_missing_sqlite(self, temp_dir: Path, missing_sqlite_idf: str) -> None:
        """Test validation fails when Output:SQLite is missing."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_sqlite_idf)

        result = validate_idf_all_features(idf_path)

        assert not result.valid
        assert "INVALID_SQLITE_OPTION" in (result.error_code or "")
        assert result.error_message is not None
        assert "Missing Output:SQLite" in result.error_message

    def test_validate_and_raise_invalid_sqlite(
        self, temp_dir: Path, invalid_sqlite_simple_idf: str
    ) -> None:
        """Test that validate_and_raise raises SimulationError for invalid SQLite."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(invalid_sqlite_simple_idf)

        with pytest.raises(SimulationError) as exc_info:
            validate_and_raise(idf_path)

        assert "INVALID_SQLITE_OPTION" in str(exc_info.value)
        assert "SimpleAndTabular" in str(exc_info.value)


class TestParseSimulationControl:
    """Test parsing of SimulationControl statement from IDF."""

    def test_parse_valid_simulation_control(self) -> None:
        """Test parsing SimulationControl with all 7 fields."""
        idf_content = """
SimulationControl,
  Yes,  !- Do Zone Sizing Calculation
  Yes,  !- Do System Sizing Calculation
  Yes,  !- Do Plant Sizing Calculation
  Yes,  !- Run Simulation for Sizing Periods
  Yes,  !- Run Simulation for Weather File Run Periods
  No,   !- Do HVAC Sizing Simulation for Sizing Periods
  1;    !- Maximum Number of HVAC Sizing Simulation Passes
"""
        requirement = SimulationControlRequirement(
            field_name="Run Simulation for Weather File Run Periods",
            field_position=5,
            required_value="Yes",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = SimulationControlValidator(requirement)
        fields = validator.parse(idf_content)

        assert fields is not None
        assert len(fields) == 7
        assert fields[1] == "Yes"
        assert fields[2] == "Yes"
        assert fields[3] == "Yes"
        assert fields[4] == "Yes"
        assert fields[5] == "Yes"
        assert fields[6] == "No"
        assert fields[7] == "1"

    def test_parse_case_insensitive(self) -> None:
        """Test that parsing is case-insensitive."""
        idf_content = """
simulationcontrol,
  YES,
  yes,
  Yes,
  NO,
  no,
  No,
  1;
"""
        requirement = SimulationControlRequirement(
            field_name="Run Simulation for Weather File Run Periods",
            field_position=5,
            required_value="Yes",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = SimulationControlValidator(requirement)
        fields = validator.parse(idf_content)

        assert fields is not None
        assert fields[1] == "YES"
        assert fields[2] == "yes"
        assert fields[3] == "Yes"
        assert fields[4] == "NO"
        assert fields[5] == "no"
        assert fields[6] == "No"

    def test_parse_compact_format(self) -> None:
        """Test parsing compact format without comments."""
        idf_content = "SimulationControl,Yes,Yes,Yes,Yes,Yes,No,1;"
        requirement = SimulationControlRequirement(
            field_name="Run Simulation for Weather File Run Periods",
            field_position=5,
            required_value="Yes",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = SimulationControlValidator(requirement)
        fields = validator.parse(idf_content)

        assert fields is not None
        assert len(fields) == 7
        assert fields[5] == "Yes"

    def test_parse_missing_simulation_control(self) -> None:
        """Test parsing IDF without SimulationControl statement."""
        idf_content = """
Version,25.1;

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
        requirement = SimulationControlRequirement(
            field_name="Run Simulation for Weather File Run Periods",
            field_position=5,
            required_value="Yes",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = SimulationControlValidator(requirement)
        fields = validator.parse(idf_content)
        assert fields is None


class TestCheckSimulationControlRequirement:
    """Test checking if SimulationControl requirement is met."""

    def test_valid_field_5_yes(self) -> None:
        """Test validation passes when field 5 = Yes."""
        simulation_control = {1: "Yes", 2: "Yes", 3: "Yes", 4: "Yes", 5: "Yes", 6: "No", 7: "1"}
        requirement = SimulationControlRequirement(
            field_name="Run Simulation for Weather File Run Periods",
            field_position=5,
            required_value="Yes",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = SimulationControlValidator(requirement)
        errors = validator.validate(simulation_control)
        assert len(errors) == 0

    def test_valid_case_insensitive(self) -> None:
        """Test case-insensitive validation."""
        requirement = SimulationControlRequirement(
            field_name="Run Simulation for Weather File Run Periods",
            field_position=5,
            required_value="Yes",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = SimulationControlValidator(requirement)
        # Test different case variations
        assert len(validator.validate({5: "yes"})) == 0
        assert len(validator.validate({5: "YES"})) == 0
        assert len(validator.validate({5: "Yes"})) == 0
        assert len(validator.validate({5: "yEs"})) == 0

    def test_invalid_field_5_no(self) -> None:
        """Test validation fails when field 5 = NO."""
        simulation_control = {1: "Yes", 2: "Yes", 3: "Yes", 4: "Yes", 5: "NO", 6: "No", 7: "1"}
        requirement = SimulationControlRequirement(
            field_name="Run Simulation for Weather File Run Periods",
            field_position=5,
            required_value="Yes",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = SimulationControlValidator(requirement)
        errors = validator.validate(simulation_control)
        assert len(errors) > 0

    def test_missing_simulation_control(self) -> None:
        """Test validation fails when SimulationControl is None."""
        requirement = SimulationControlRequirement(
            field_name="Run Simulation for Weather File Run Periods",
            field_position=5,
            required_value="Yes",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = SimulationControlValidator(requirement)
        errors = validator.validate(None)
        assert len(errors) > 0

    def test_missing_field(self) -> None:
        """Test validation fails when required field is missing."""
        simulation_control = {1: "Yes", 2: "Yes", 3: "Yes", 4: "Yes"}  # Field 5 missing
        requirement = SimulationControlRequirement(
            field_name="Run Simulation for Weather File Run Periods",
            field_position=5,
            required_value="Yes",
            description="Test",
            error_code="TEST_001",
            example="",
        )
        validator = SimulationControlValidator(requirement)
        errors = validator.validate(simulation_control)
        assert len(errors) > 0


class TestValidateSimulationControl:
    """Test IDF validation including SimulationControl requirement."""

    def test_valid_idf_with_sim_control(self, temp_dir: Path, valid_idf_content: str) -> None:
        """Test validation passes with correct SimulationControl."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(valid_idf_content)

        result = validate_idf_all_features(idf_path)

        assert result.valid
        assert len(result.errors) == 0
        assert result.error_message is None

    def test_invalid_sim_control_field_5_no(
        self, temp_dir: Path, invalid_sim_control_no_idf: str
    ) -> None:
        """Test validation fails when field 5 = NO."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(invalid_sim_control_no_idf)

        result = validate_idf_all_features(idf_path)

        assert not result.valid
        assert "INVALID_SIMULATION_CONTROL" in (result.error_code or "")
        assert result.error_message is not None
        assert "Run Simulation for Weather File Run Periods" in result.error_message
        assert "Field 5" in result.error_message
        assert "Current: NO" in result.error_message
        assert "Required: Yes" in result.error_message

    def test_missing_sim_control(self, temp_dir: Path, missing_sim_control_idf: str) -> None:
        """Test validation fails when SimulationControl is missing."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(missing_sim_control_idf)

        result = validate_idf_all_features(idf_path)

        assert not result.valid
        assert "INVALID_SIMULATION_CONTROL" in (result.error_code or "")
        assert result.error_message is not None
        assert "Missing SimulationControl" in result.error_message

    def test_validate_and_raise_invalid_sim_control(
        self, temp_dir: Path, invalid_sim_control_no_idf: str
    ) -> None:
        """Test that validate_and_raise raises SimulationError for invalid SimulationControl."""
        idf_path = temp_dir / "test.idf"
        idf_path.write_text(invalid_sim_control_no_idf)

        with pytest.raises(SimulationError) as exc_info:
            validate_and_raise(idf_path)

        assert "INVALID_SIMULATION_CONTROL" in str(exc_info.value)
        assert "Run Simulation for Weather File Run Periods" in str(exc_info.value)
