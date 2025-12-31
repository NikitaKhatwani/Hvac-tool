"""IDF validation for required output variables and features."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path  # noqa: TC003
from typing import Any, Generic, TypeVar

from core.exceptions import SimulationError
from core.logging import get_logger

logger = get_logger(__name__)

# ============================================================================
# New Validator Framework
# ============================================================================

# Type variable for parsed data
ParsedDataT = TypeVar("ParsedDataT")


@dataclass
class ValidationError:
    """Standardized validation error with consistent formatting."""

    error_code: str
    description: str
    example: str
    context: dict[str, str] = field(default_factory=dict)

    def format_message(self) -> str:
        """
        Format error message consistently.

        Returns:
            Formatted error message string
        """
        lines = [f"[{self.error_code}] {self.description}", f"  Example: {self.example}"]

        if self.context:
            for key, value in self.context.items():
                lines.insert(-1, f"  {key}: {value}")

        return "\n".join(lines)


class IDFValidator(ABC, Generic[ParsedDataT]):
    """
    Abstract base class for IDF validators.

    Each validator is responsible for:
    1. Parsing relevant IDF content into structured data
    2. Validating parsed data against requirements
    3. Generating standardized validation errors
    """

    @abstractmethod
    def parse(self, idf_content: str) -> ParsedDataT:
        """
        Parse relevant content from IDF file.

        Args:
            idf_content: Full IDF file content as string

        Returns:
            Parsed data in validator-specific format
        """
        pass

    @abstractmethod
    def validate(self, parsed_data: ParsedDataT) -> list[ValidationError]:
        """
        Validate parsed data against requirements.

        Args:
            parsed_data: Data returned from parse()

        Returns:
            List of validation errors (empty list if valid)
        """
        pass

    @property
    @abstractmethod
    def validator_name(self) -> str:
        """Human-readable name for this validator."""
        pass

    def run(self, idf_content: str) -> list[ValidationError]:
        """
        Convenience method to parse and validate in one call.

        Args:
            idf_content: Full IDF file content as string

        Returns:
            List of validation errors
        """
        parsed_data = self.parse(idf_content)
        return self.validate(parsed_data)


class ValidatorRegistry:
    """
    Registry for IDF validators.

    Provides a centralized mechanism for registering and running validators.
    """

    def __init__(self) -> None:
        self._validators: list[IDFValidator[Any]] = []

    def register(self, validator: IDFValidator[Any]) -> None:
        """
        Register a new validator.

        Args:
            validator: Validator instance to register
        """
        self._validators.append(validator)
        logger.debug("registered_validator", name=validator.validator_name)

    def validate(self, idf_content: str) -> list[ValidationError]:
        """
        Run all registered validators against IDF content.

        Args:
            idf_content: Full IDF file content as string

        Returns:
            Aggregated list of all validation errors
        """
        all_errors: list[ValidationError] = []

        for validator in self._validators:
            logger.debug("running_validator", name=validator.validator_name)
            errors = validator.run(idf_content)
            all_errors.extend(errors)

            if errors:
                logger.warning(
                    "validator_failed",
                    name=validator.validator_name,
                    error_count=len(errors),
                )

        return all_errors

    def clear(self) -> None:
        """Clear all registered validators."""
        self._validators.clear()


# Global registry instance
_default_registry = ValidatorRegistry()


def get_default_registry() -> ValidatorRegistry:
    """
    Get the default validator registry.

    Returns:
        Default ValidatorRegistry instance
    """
    return _default_registry


# ============================================================================
# Requirement Dataclasses
# ============================================================================


@dataclass
class OutputVariableRequirement:
    """Definition of a required Output:Variable in the IDF."""

    variable_name: str
    description: str
    feature: str
    error_code: str
    example: str


@dataclass
class OutputSQLiteRequirement:
    """Definition of required Output:SQLite configuration in the IDF."""

    required_option: str
    description: str
    error_code: str
    example: str


@dataclass
class SimulationControlRequirement:
    """Definition of required SimulationControl configuration in the IDF."""

    field_name: str
    field_position: int
    required_value: str
    description: str
    error_code: str
    example: str


@dataclass
class ValidationResult:
    """Result of IDF validation."""

    valid: bool
    errors: list[ValidationError] = field(default_factory=list)
    error_message: str | None = None
    error_code: str | None = None

    @classmethod
    def from_errors(cls, errors: list[ValidationError]) -> ValidationResult:
        """
        Create ValidationResult from list of ValidationError objects.

        Args:
            errors: List of validation errors

        Returns:
            ValidationResult instance
        """
        if not errors:
            return cls(valid=True, errors=[])

        # Build aggregated error message
        error_messages = [error.format_message() for error in errors]
        error_message = "\n\n".join(error_messages)

        # Build comma-separated error codes
        error_code = ",".join(error.error_code for error in errors)

        return cls(
            valid=False,
            errors=errors,
            error_message=error_message,
            error_code=error_code,
        )


# ============================================================================
# Concrete Validator Implementations
# ============================================================================


class OutputVariableValidator(IDFValidator[list[str]]):
    """Validates required Output:Variable statements in IDF files."""

    def __init__(self, requirements: list[OutputVariableRequirement]) -> None:
        """
        Initialize validator with requirements.

        Args:
            requirements: List of output variable requirements to check
        """
        self.requirements = requirements

    @property
    def validator_name(self) -> str:
        """Return validator name."""
        return "Output Variables"

    def parse(self, idf_content: str) -> list[str]:
        """
        Parse Output:Variable statements from IDF content.

        Args:
            idf_content: Full IDF file content as string

        Returns:
            List of variable names found in Output:Variable statements
        """
        output_vars = []

        # Pattern to match Output:Variable statements
        # Format: Output:Variable, key, variable_name, reporting_frequency;
        pattern = r"Output:Variable\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^;]+)\s*;"

        for match in re.finditer(pattern, idf_content, re.IGNORECASE):
            # Extract variable name (second capture group)
            variable_name = match.group(2).strip()
            output_vars.append(variable_name)

        logger.debug("parsed_output_variables", count=len(output_vars), variables=output_vars)

        return output_vars

    def validate(self, parsed_data: list[str]) -> list[ValidationError]:
        """
        Check all requirements against parsed variables.

        Args:
            parsed_data: List of output variable names from parse()

        Returns:
            List of validation errors
        """
        errors = []

        for requirement in self.requirements:
            if not self._check_requirement(parsed_data, requirement):
                errors.append(
                    ValidationError(
                        error_code=requirement.error_code,
                        description=(
                            f"{requirement.variable_name}\n"
                            f"  Feature: {requirement.feature}\n"
                            f"  Description: {requirement.description}"
                        ),
                        example=requirement.example,
                    )
                )
                logger.warning(
                    "missing_required_output_variable",
                    variable=requirement.variable_name,
                    feature=requirement.feature,
                    error_code=requirement.error_code,
                )

        return errors

    @staticmethod
    def _check_requirement(output_vars: list[str], requirement: OutputVariableRequirement) -> bool:
        """
        Check if a specific variable requirement is met.

        Args:
            output_vars: List of variable names found in IDF
            requirement: Variable requirement to check

        Returns:
            True if requirement is satisfied
        """
        return any(var.lower() == requirement.variable_name.lower() for var in output_vars)


class OutputSQLiteValidator(IDFValidator[str | None]):
    """Validates Output:SQLite configuration in IDF files."""

    def __init__(self, requirement: OutputSQLiteRequirement) -> None:
        """
        Initialize validator with requirement.

        Args:
            requirement: Output:SQLite requirement to check
        """
        self.requirement = requirement

    @property
    def validator_name(self) -> str:
        """Return validator name."""
        return "Output SQLite"

    def parse(self, idf_content: str) -> str | None:
        """
        Parse Output:SQLite statement from IDF content.

        Args:
            idf_content: Full IDF file content as string

        Returns:
            SQLite option type if found, None otherwise
        """
        # Pattern to match Output:SQLite statements
        # Format: Output:SQLite, option_type;
        pattern = r"Output:SQLite\s*,\s*([^;]+)\s*;"

        match = re.search(pattern, idf_content, re.IGNORECASE)

        if match:
            option_type = match.group(1).strip()
            logger.debug("parsed_output_sqlite", option_type=option_type)
            return option_type

        logger.warning("output_sqlite_not_found")
        return None

    def validate(self, parsed_data: str | None) -> list[ValidationError]:
        """
        Check SQLite requirement.

        Args:
            parsed_data: SQLite option from parse()

        Returns:
            List of validation errors
        """
        if parsed_data is None:
            return [
                ValidationError(
                    error_code=self.requirement.error_code,
                    description=f"Missing Output:SQLite object\n  Description: {self.requirement.description}",
                    example=self.requirement.example,
                )
            ]

        if parsed_data.lower() != self.requirement.required_option.lower():
            return [
                ValidationError(
                    error_code=self.requirement.error_code,
                    description=f"Invalid Output:SQLite option: '{parsed_data}'\n  Description: {self.requirement.description}",
                    example=self.requirement.example,
                    context={
                        "Required": self.requirement.required_option,
                    },
                )
            ]

        return []


class SimulationControlValidator(IDFValidator[dict[int, str] | None]):
    """Validates SimulationControl configuration in IDF files."""

    def __init__(self, requirement: SimulationControlRequirement) -> None:
        """
        Initialize validator with requirement.

        Args:
            requirement: SimulationControl requirement to check
        """
        self.requirement = requirement

    @property
    def validator_name(self) -> str:
        """Return validator name."""
        return "Simulation Control"

    def parse(self, idf_content: str) -> dict[int, str] | None:
        """
        Parse SimulationControl statement from IDF content.

        Args:
            idf_content: Full IDF file content as string

        Returns:
            Dictionary mapping field positions (1-7) to values, or None if not found
        """
        # Pattern to match SimulationControl statements
        # Format: SimulationControl, field1, field2, ..., field7;
        # Fields can span multiple lines and include comments
        pattern = r"SimulationControl\s*,\s*([^;]+);"

        match = re.search(pattern, idf_content, re.IGNORECASE | re.DOTALL)

        if match:
            # Extract all fields (everything between "SimulationControl," and ";")
            fields_text = match.group(1)

            # Remove comments: split by "!" and keep only content before each comment
            lines = fields_text.split("\n")
            cleaned_lines = [line.split("!")[0] for line in lines]

            # Join back and split by commas to get individual fields
            cleaned_text = "".join(cleaned_lines)
            field_values = [f.strip() for f in cleaned_text.split(",") if f.strip()]

            # Create dictionary mapping field position to value
            # Field positions are 1-indexed (field 1, field 2, etc.)
            field_dict = {i + 1: value for i, value in enumerate(field_values)}

            logger.debug("parsed_simulation_control", fields=field_dict)
            return field_dict

        logger.warning("simulation_control_not_found")
        return None

    def validate(self, parsed_data: dict[int, str] | None) -> list[ValidationError]:
        """
        Check SimulationControl requirement.

        Args:
            parsed_data: Dictionary of field positions to values from parse()

        Returns:
            List of validation errors
        """
        if parsed_data is None:
            return [
                ValidationError(
                    error_code=self.requirement.error_code,
                    description=f"Missing SimulationControl object\n  Description: {self.requirement.description}",
                    example=self.requirement.example,
                )
            ]

        field_value = parsed_data.get(self.requirement.field_position)

        if field_value is None or field_value.lower() != self.requirement.required_value.lower():
            current_value = field_value if field_value is not None else "N/A"
            return [
                ValidationError(
                    error_code=self.requirement.error_code,
                    description=(
                        f"Invalid SimulationControl configuration\n"
                        f"  Field: {self.requirement.field_name} (Field {self.requirement.field_position})\n"
                        f"  Description: {self.requirement.description}"
                    ),
                    example=self.requirement.example,
                    context={
                        "Current": current_value,
                        "Required": self.requirement.required_value,
                    },
                )
            ]

        return []


# ============================================================================
# Requirements Definitions
# ============================================================================

# Define required output variables for temperature bins feature
TEMPERATURE_BINS_REQUIREMENTS = [
    OutputVariableRequirement(
        variable_name="Site Outdoor Air Drybulb Temperature",
        description="Outdoor air dry-bulb temperature required for temperature binning",
        feature="temperature_bins",
        error_code="MISSING_OUTDOOR_TEMP",
        example="Output:Variable,*,Site Outdoor Air Drybulb Temperature,Hourly;",
    ),
    OutputVariableRequirement(
        variable_name="Zone Air System Sensible Heating Rate",
        description="Heating loads/energy required for temperature binning (Rate)",
        feature="temperature_bins",
        error_code="MISSING_HEATING_LOADS",
        example="Output:Variable,*,Zone Air System Sensible Heating Rate,Hourly;",
    ),
    OutputVariableRequirement(
        variable_name="Zone Air System Sensible Cooling Rate",
        description="Cooling loads/energy required for temperature binning (Rate)",
        feature="temperature_bins",
        error_code="MISSING_COOLING_LOADS",
        example="Output:Variable,*,Zone Air System Sensible Cooling Rate,Hourly;",
    ),
]

# Define required output variables for EoL Calculator ventilation data export
VENTILATION_LOAD_REQUIREMENTS = [
    OutputVariableRequirement(
        variable_name="Zone Mechanical Ventilation Heating Load Increase Energy",
        description="Ventilation heating load required for EoL Calculator export",
        feature="calculator_export",
        error_code="MISSING_VENT_HEATING",
        example="Output:Variable,*,Zone Mechanical Ventilation Heating Load Increase Energy,Hourly;",
    ),
    OutputVariableRequirement(
        variable_name="Zone Mechanical Ventilation Cooling Load Increase Energy",
        description="Ventilation cooling load required for EoL Calculator export",
        feature="calculator_export",
        error_code="MISSING_VENT_COOLING",
        example="Output:Variable,*,Zone Mechanical Ventilation Cooling Load Increase Energy,Hourly;",
    ),
]

# Define required output variables for thermostat setpoint visualization
THERMOSTAT_SETPOINT_REQUIREMENTS = [
    OutputVariableRequirement(
        variable_name="Zone Thermostat Heating Setpoint Temperature",
        description="Heating setpoint temperature for zone temperature visualization",
        feature="thermostat_setpoints",
        error_code="MISSING_HEATING_SETPOINT",
        example="Output:Variable,*,Zone Thermostat Heating Setpoint Temperature,Hourly;",
    ),
    OutputVariableRequirement(
        variable_name="Zone Thermostat Cooling Setpoint Temperature",
        description="Cooling setpoint temperature for zone temperature visualization",
        feature="thermostat_setpoints",
        error_code="MISSING_COOLING_SETPOINT",
        example="Output:Variable,*,Zone Thermostat Cooling Setpoint Temperature,Hourly;",
    ),
]

# Required Output:SQLite configuration
OUTPUT_SQLITE_REQUIREMENT = OutputSQLiteRequirement(
    required_option="SimpleAndTabular",
    description="SQLite output must use 'SimpleAndTabular' option to generate SQL database with detailed results",
    error_code="INVALID_SQLITE_OPTION",
    example="Output:SQLite,SimpleAndTabular;",
)

# Required SimulationControl configuration
SIMULATION_CONTROL_REQUIREMENT = SimulationControlRequirement(
    field_name="Run Simulation for Weather File Run Periods",
    field_position=5,
    required_value="Yes",
    description="Weather file simulations must be enabled to provide annual energy performance results",
    error_code="INVALID_SIMULATION_CONTROL",
    example="SimulationControl,Yes,Yes,Yes,Yes,Yes,No,1;  !- Field 5 must be Yes",
)


# ============================================================================
# Registry Initialization
# ============================================================================


def _initialize_default_registry() -> None:
    """Initialize the default registry with standard validators."""
    registry = get_default_registry()

    # Register output variable validator
    registry.register(
        OutputVariableValidator(
            TEMPERATURE_BINS_REQUIREMENTS
            + VENTILATION_LOAD_REQUIREMENTS
            + THERMOSTAT_SETPOINT_REQUIREMENTS
        )
    )

    # Register SQLite validator
    registry.register(OutputSQLiteValidator(OUTPUT_SQLITE_REQUIREMENT))

    # Register SimulationControl validator
    registry.register(SimulationControlValidator(SIMULATION_CONTROL_REQUIREMENT))


# Call on module import
_initialize_default_registry()


# ============================================================================
# Public Validation API
# ============================================================================


def validate_idf_all_features(
    idf_path: Path, registry: ValidatorRegistry | None = None
) -> ValidationResult:
    """
    Validate IDF file using all registered validators.

    Args:
        idf_path: Path to the IDF file to validate
        registry: Optional custom validator registry (uses default if None)

    Returns:
        ValidationResult with validation status and errors

    Raises:
        FileNotFoundError: If IDF file does not exist
    """
    if not idf_path.exists():
        raise FileNotFoundError(f"IDF file not found: {idf_path}")

    # Read IDF content once
    idf_content = idf_path.read_text(encoding="utf-8")

    # Use default registry if none provided
    if registry is None:
        registry = get_default_registry()

    # Run all validators
    errors = registry.validate(idf_content)

    # Build result
    result = ValidationResult.from_errors(errors)

    if result.valid:
        logger.info("idf_validation_passed", all_features=True)
    else:
        logger.error(
            "idf_validation_failed",
            error_count=len(errors),
            error_codes=result.error_code,
        )

    return result


def validate_and_raise(idf_path: Path) -> None:
    """
    Validate IDF and raise SimulationError if validation fails.

    Args:
        idf_path: Path to the IDF file to validate

    Raises:
        SimulationError: If validation fails with detailed error message and code
    """
    result = validate_idf_all_features(idf_path)

    if not result.valid:
        raise SimulationError(
            f"IDF validation failed: {result.error_code}\n\n{result.error_message}"
        )
