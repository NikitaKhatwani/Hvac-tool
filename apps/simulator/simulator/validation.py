"""IDF validation for required output variables and features."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path  # noqa: TC003

from core.exceptions import SimulationError
from core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class OutputVariableRequirement:
    """Definition of a required Output:Variable in the IDF."""

    variable_name: str
    description: str
    feature: str
    error_code: str
    example: str


@dataclass
class ValidationResult:
    """Result of IDF validation."""

    valid: bool
    missing_variables: list[OutputVariableRequirement]
    error_message: str | None = None
    error_code: str | None = None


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
        variable_name="Heating",
        description="Heating loads/energy required for temperature binning (Rate or Energy)",
        feature="temperature_bins",
        error_code="MISSING_HEATING_LOADS",
        example="Output:Variable,*,Zone Ideal Loads Zone Total Heating Energy Rate,Hourly;",
    ),
    OutputVariableRequirement(
        variable_name="Cooling",
        description="Cooling loads/energy required for temperature binning (Rate or Energy)",
        feature="temperature_bins",
        error_code="MISSING_COOLING_LOADS",
        example="Output:Variable,*,Zone Ideal Loads Zone Total Cooling Energy Rate,Hourly;",
    ),
]

# All required variables across all features
ALL_REQUIREMENTS = TEMPERATURE_BINS_REQUIREMENTS.copy()


def parse_output_variables(idf_content: str) -> list[str]:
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


def check_variable_requirement(
    output_vars: list[str], requirement: OutputVariableRequirement
) -> bool:
    """
    Check if a specific variable requirement is met.

    Args:
        output_vars: List of variable names found in IDF
        requirement: Variable requirement to check

    Returns:
        True if requirement is satisfied
    """
    # Check for exact match or partial match (case-insensitive)
    # For heating/cooling, we allow any variable containing the keyword
    for var in output_vars:
        var_lower = var.lower()
        req_lower = requirement.variable_name.lower()

        # Exact match
        if var_lower == req_lower:
            return True

        # For heating/cooling, allow partial matches
        if (
            requirement.variable_name in ["Heating", "Cooling"]
            and req_lower in var_lower
            and ("rate" in var_lower or "energy" in var_lower)
        ):
            return True

    return False


def validate_idf_for_feature(idf_path: Path, feature: str = "temperature_bins") -> ValidationResult:
    """
    Validate IDF file for required output variables for a specific feature.

    Args:
        idf_path: Path to the IDF file to validate
        feature: Feature to validate for (default: "temperature_bins")

    Returns:
        ValidationResult with validation status and missing variables

    Raises:
        FileNotFoundError: If IDF file does not exist
    """
    if not idf_path.exists():
        raise FileNotFoundError(f"IDF file not found: {idf_path}")

    # Read IDF content
    idf_content = idf_path.read_text(encoding="utf-8")

    # Parse output variables from IDF
    output_vars = parse_output_variables(idf_content)

    # Get requirements for the specified feature
    requirements = [req for req in ALL_REQUIREMENTS if req.feature == feature]

    # Check each requirement
    missing_variables = []
    for requirement in requirements:
        if not check_variable_requirement(output_vars, requirement):
            missing_variables.append(requirement)
            logger.warning(
                "missing_required_output_variable",
                variable=requirement.variable_name,
                feature=feature,
                error_code=requirement.error_code,
            )

    # Build result
    if missing_variables:
        error_messages = []
        for req in missing_variables:
            error_messages.append(
                f"[{req.error_code}] Missing required output variable: {req.variable_name}\n"
                f"  Description: {req.description}\n"
                f"  Example: {req.example}"
            )

        error_message = "\n\n".join(error_messages)
        error_code = ",".join(req.error_code for req in missing_variables)

        logger.error(
            "idf_validation_failed",
            feature=feature,
            missing_count=len(missing_variables),
            error_codes=error_code,
        )

        return ValidationResult(
            valid=False,
            missing_variables=missing_variables,
            error_message=error_message,
            error_code=error_code,
        )

    logger.info("idf_validation_passed", feature=feature, variables_found=len(output_vars))

    return ValidationResult(valid=True, missing_variables=[])


def validate_idf_all_features(idf_path: Path) -> ValidationResult:
    """
    Validate IDF file for all required output variables across all features.

    Args:
        idf_path: Path to the IDF file to validate

    Returns:
        ValidationResult with validation status and missing variables

    Raises:
        FileNotFoundError: If IDF file does not exist
    """
    if not idf_path.exists():
        raise FileNotFoundError(f"IDF file not found: {idf_path}")

    # Read IDF content
    idf_content = idf_path.read_text(encoding="utf-8")

    # Parse output variables from IDF
    output_vars = parse_output_variables(idf_content)

    # Check all requirements
    missing_variables = []
    for requirement in ALL_REQUIREMENTS:
        if not check_variable_requirement(output_vars, requirement):
            missing_variables.append(requirement)

    # Build result
    if missing_variables:
        # Group by feature
        features = list({req.feature for req in missing_variables})

        error_messages = [
            f"IDF validation failed for features: {', '.join(features)}",
            "",
            "Missing required output variables:",
            "",
        ]

        for req in missing_variables:
            error_messages.extend(
                [
                    f"[{req.error_code}] {req.variable_name}",
                    f"  Feature: {req.feature}",
                    f"  Description: {req.description}",
                    f"  Example: {req.example}",
                    "",
                ]
            )

        error_message = "\n".join(error_messages)
        error_code = ",".join(req.error_code for req in missing_variables)

        logger.error(
            "idf_validation_failed",
            missing_count=len(missing_variables),
            features=features,
            error_codes=error_code,
        )

        return ValidationResult(
            valid=False,
            missing_variables=missing_variables,
            error_message=error_message,
            error_code=error_code,
        )

    logger.info(
        "idf_validation_passed",
        all_features=True,
        variables_found=len(output_vars),
    )

    return ValidationResult(valid=True, missing_variables=[])


def validate_and_raise(idf_path: Path, feature: str | None = None) -> None:
    """
    Validate IDF and raise SimulationError if validation fails.

    Args:
        idf_path: Path to the IDF file to validate
        feature: Specific feature to validate, or None for all features

    Raises:
        SimulationError: If validation fails with detailed error message and code
    """
    if feature:
        result = validate_idf_for_feature(idf_path, feature)
    else:
        result = validate_idf_all_features(idf_path)

    if not result.valid:
        raise SimulationError(
            f"IDF validation failed: {result.error_code}\n\n{result.error_message}"
        )
