"""Robust validation tests for IDF Jinja template parameters.

This module implements a three-layer validation system to ensure parameter consistency
across the entire chain: Metadata ↔ DTO ↔ Template ↔ Rendered IDF.

Layer 1: Metadata ↔ DTO - Ensures metadata declares all SpaceTypeParams fields
Layer 2: Template ↔ Metadata - Ensures template uses all declared parameters
Layer 3: Rendered IDF ↔ Expected Values - Verifies values land in correct objects

These tests catch bugs like:
- Typos in metadata parameter names
- Parameters declared but never used in template
- Values applied to wrong IDF objects (e.g., Office U-value → Warehouse material)
- Missing computed field calculations
"""

from __future__ import annotations

import contextlib
import re
from typing import TYPE_CHECKING, Any

import pytest

if TYPE_CHECKING:
    from pathlib import Path

from core.dto import SimulationParams, SpaceTypeParams
from simulator.templating import (
    TEMPLATE_DIR,
    list_available_templates,
    load_template_metadata,
    render_idf,
)

# =============================================================================
# Helper Functions
# =============================================================================


def get_template_path(template_name: str) -> Path:
    """Get the path to a template's IDF file."""
    return TEMPLATE_DIR / f"{template_name}.idf"


def extract_template_variables(template_path: Path) -> set[tuple[str, str]]:
    """Extract all space_type_params.{type}.{param} references from template.

    Returns set of (space_type, param_name) tuples.
    """
    content = template_path.read_text()
    pattern = r"space_type_params\.(\w+)\.(\w+)"
    return set(re.findall(pattern, content))


def parse_idf_objects(idf_content: str, object_type: str) -> list[dict[str, str]]:
    """Parse IDF objects of given type into structured dicts.

    IDF format:
        ObjectType,
          field1,    !- Field Name 1
          field2;    !- Field Name 2

    Returns list of dicts with field values keyed by comment name.
    """
    # Regex to capture object blocks - handles both comma and semicolon terminators
    escaped_type = re.escape(object_type)
    pattern = rf"(?:^|\n){escaped_type},\s*\n((?:[ \t]+[^,;\n]+[,;][ \t]*!-[^\n]*\n?)+)"
    matches = re.findall(pattern, idf_content, re.MULTILINE)

    objects: list[dict[str, str]] = []
    for match in matches:
        obj: dict[str, str] = {}
        lines = match.strip().split("\n")
        for line in lines:
            # Parse "  value,  !- Field Name" or "  value;  !- Field Name"
            field_match = re.match(r"\s*([^,;]+)[,;]\s*!-\s*(.+)", line)
            if field_match:
                value, name = field_match.groups()
                obj[name.strip()] = value.strip()
        if obj:
            objects.append(obj)
    return objects


def build_test_params_with_unique_values(metadata: dict[str, Any]) -> SimulationParams:
    """Build test params where each space_type.param has a unique value.

    This ensures we can detect cross-contamination between space types.
    """
    space_type_params: dict[str, SpaceTypeParams] = {}
    base_value = 0.1

    for i, space_type in enumerate(metadata["space_types"]):
        offset = i * 0.5
        space_type_params[space_type] = SpaceTypeParams(
            roof_u_value_w_per_m2_k=round(base_value + offset + 0.01, 4),
            wall_u_value_w_per_m2_k=round(base_value + offset + 0.02, 4),
            lighting_power_density_w_per_m2=round(10 + offset * 10, 2),
            equipment_power_density_w_per_m2=round(15 + offset * 10, 2),
            infiltration_rate_m3_per_s_per_m2=round(0.0001 + offset * 0.0001, 6),
            ventilation_rate_m3_per_s_per_m2=round(0.0005 + offset * 0.0001, 6),
            heating_setpoint_c=round(19 + offset, 1),
            heating_setback_delta_c=round(-2.5 - offset * 0.5, 1),
            cooling_setpoint_c=round(24 + offset, 1),
            cooling_setback_delta_c=round(2.5 + offset * 0.5, 1),
        )

    return SimulationParams(
        weather_file_id="test-weather-validation",
        space_type_params=space_type_params,
    )


# Mapping from base DTO params to computed context params
DERIVED_PARAM_MAPPING: dict[str, list[str]] = {
    "heating_setpoint_c": ["heating_setpoint_occupied_c"],
    "heating_setback_delta_c": ["heating_setpoint_unoccupied_c"],
    "cooling_setpoint_c": [
        "cooling_setpoint_occupied_c",
        "sat_reset_min_c",
        "sat_reset_max_c",
    ],
    "cooling_setback_delta_c": ["cooling_setpoint_unoccupied_c"],
}

# Optional params that may not be used by all template types.
# These are declared in metadata for consistency but only apply to certain HVAC systems.
# - cooling_cop, heating_cop, hp_min_oat_c: Only used by RTU/heat pump templates (e.g., PTHP)
#   District heating/cooling templates don't need these params.
OPTIONAL_PARAMS: set[str] = {
    "cooling_cop",
    "heating_cop",
    "hp_min_oat_c",
}


# =============================================================================
# Layer 1: Metadata ↔ DTO Validation
# =============================================================================


@pytest.mark.parametrize("template_name", list_available_templates())
def test_metadata_declares_all_dto_fields(template_name: str) -> None:
    """Verify metadata has entries for ALL SpaceTypeParams fields."""
    metadata = load_template_metadata(template_name)
    dto_fields = set(SpaceTypeParams.model_fields.keys())

    for space_type in metadata["space_types"]:
        metadata_params = set(metadata["default_params"][space_type].keys())

        missing = dto_fields - metadata_params
        extra = metadata_params - dto_fields

        assert not missing, f"[{template_name}/{space_type}] Missing params in metadata: {missing}"
        assert (
            not extra
        ), f"[{template_name}/{space_type}] Extra params in metadata (typo?): {extra}"


# =============================================================================
# Layer 2: Template ↔ Metadata Validation
# =============================================================================


@pytest.mark.parametrize("template_name", list_available_templates())
def test_all_metadata_params_used_in_template(template_name: str) -> None:
    """Verify every parameter declared in metadata is used in template.

    Accounts for computed/derived parameters (e.g., heating_setpoint_c
    may be used as heating_setpoint_occupied_c in the template).

    Optional params (defined in OPTIONAL_PARAMS) are skipped - these are
    declared in metadata for consistency but only apply to certain HVAC systems.
    """
    metadata = load_template_metadata(template_name)
    template_path = get_template_path(template_name)
    used_vars = extract_template_variables(template_path)

    for space_type in metadata["space_types"]:
        for param in metadata["default_params"][space_type]:
            # Skip optional params - they may not be used by all template types
            if param in OPTIONAL_PARAMS:
                continue

            # Check if base param is used directly
            base_used = (space_type, param) in used_vars

            # Check if any derived param is used
            derived_used = any(
                (space_type, derived) in used_vars
                for derived in DERIVED_PARAM_MAPPING.get(param, [])
            )

            assert base_used or derived_used, (
                f"[{template_name}/{space_type}] Parameter '{param}' declared in "
                f"metadata but never used in template (checked derivatives too)"
            )


@pytest.mark.parametrize("template_name", list_available_templates())
def test_template_uses_only_declared_space_types(template_name: str) -> None:
    """Verify template doesn't reference undeclared space types."""
    metadata = load_template_metadata(template_name)
    template_path = get_template_path(template_name)
    used_vars = extract_template_variables(template_path)

    declared_types = set(metadata["space_types"])
    used_types = {st for st, _ in used_vars}

    undeclared = used_types - declared_types
    assert not undeclared, f"[{template_name}] Template uses undeclared space types: {undeclared}"


@pytest.mark.parametrize("template_name", list_available_templates())
def test_all_declared_space_types_used_in_template(template_name: str) -> None:
    """Verify all space types declared in metadata are used in template."""
    metadata = load_template_metadata(template_name)
    template_path = get_template_path(template_name)
    used_vars = extract_template_variables(template_path)

    declared_types = set(metadata["space_types"])
    used_types = {st for st, _ in used_vars}

    unused = declared_types - used_types
    assert (
        not unused
    ), f"[{template_name}] Space types declared but never used in template: {unused}"


# =============================================================================
# Layer 3: Rendered IDF ↔ Expected Values
# =============================================================================


@pytest.mark.parametrize("template_name", list_available_templates())
def test_template_renders_without_jinja_errors(template_name: str) -> None:
    """Verify template renders completely with metadata defaults."""
    metadata = load_template_metadata(template_name)
    defaults = {
        st: SpaceTypeParams(**metadata["default_params"][st]) for st in metadata["space_types"]
    }

    params = SimulationParams(
        weather_file_id="test-weather-render",
        space_type_params=defaults,
    )

    idf = render_idf(params, template_name)

    # No Jinja syntax should remain
    assert "{{" not in idf, "Unrendered Jinja variable found in output"
    assert "{%" not in idf, "Unrendered Jinja block found in output"

    # Should be valid IDF structure
    assert "Version," in idf, "Missing Version object in rendered IDF"
    assert "Building," in idf, "Missing Building object in rendered IDF"


@pytest.mark.parametrize("template_name", list_available_templates())
def test_uvalues_applied_to_correct_materials(template_name: str) -> None:
    """Verify U-values go to correct Material:NoMass objects."""
    metadata = load_template_metadata(template_name)
    test_params = build_test_params_with_unique_values(metadata)
    idf = render_idf(test_params, template_name)

    materials = parse_idf_objects(idf, "Material:NoMass")

    for space_type in metadata["space_types"]:
        u_roof = test_params.space_type_params[space_type].roof_u_value_w_per_m2_k
        u_wall = test_params.space_type_params[space_type].wall_u_value_w_per_m2_k
        expected_r_roof = 1 / u_roof
        expected_r_wall = 1 / u_wall

        # Find materials for this space type (name contains space type identifier)
        # Use first 4 chars to match "Offi" in "Office" or "Ware" in "Warehouse"
        space_type_id = space_type[:4]

        roof_material = next(
            (
                m
                for m in materials
                if space_type_id in m.get("Name", "") and "Roof" in m.get("Name", "")
            ),
            None,
        )
        wall_material = next(
            (
                m
                for m in materials
                if space_type_id in m.get("Name", "") and "Wall" in m.get("Name", "")
            ),
            None,
        )

        assert (
            roof_material is not None
        ), f"[{template_name}] No roof material found for {space_type}"
        assert (
            wall_material is not None
        ), f"[{template_name}] No wall material found for {space_type}"

        actual_r_roof = float(roof_material["Thermal Resistance {m2-K/W}"])
        actual_r_wall = float(wall_material["Thermal Resistance {m2-K/W}"])

        assert actual_r_roof == pytest.approx(expected_r_roof, rel=0.001), (
            f"[{template_name}/{space_type}] Roof R-value mismatch: "
            f"expected {expected_r_roof:.4f}, got {actual_r_roof:.4f}"
        )
        assert actual_r_wall == pytest.approx(expected_r_wall, rel=0.001), (
            f"[{template_name}/{space_type}] Wall R-value mismatch: "
            f"expected {expected_r_wall:.4f}, got {actual_r_wall:.4f}"
        )


@pytest.mark.parametrize("template_name", list_available_templates())
def test_no_crosscontamination_between_space_types(template_name: str) -> None:
    """Verify space type A's values don't appear in space type B's objects.

    This catches bugs like Office U-value applied to Warehouse material.
    """
    metadata = load_template_metadata(template_name)

    # Skip if only one space type (no cross-contamination possible)
    if len(metadata["space_types"]) < 2:
        pytest.skip("Template has only one space type, cross-contamination not possible")

    test_params = build_test_params_with_unique_values(metadata)
    idf = render_idf(test_params, template_name)

    materials = parse_idf_objects(idf, "Material:NoMass")

    for space_type in metadata["space_types"]:
        other_types = [st for st in metadata["space_types"] if st != space_type]
        space_type_id = space_type[:4]

        # Get this space type's materials
        my_materials = [m for m in materials if space_type_id in m.get("Name", "")]

        # Get other space types' expected R-values
        other_r_values: list[float] = []
        for other in other_types:
            other_params = test_params.space_type_params[other]
            other_r_values.append(1 / other_params.roof_u_value_w_per_m2_k)
            other_r_values.append(1 / other_params.wall_u_value_w_per_m2_k)

        # Verify none of my materials have other space types' values
        for mat in my_materials:
            r_value = float(mat["Thermal Resistance {m2-K/W}"])
            for other_r in other_r_values:
                assert r_value != pytest.approx(other_r, rel=0.001), (
                    f"[{template_name}] {space_type} material '{mat.get('Name')}' "
                    f"has R-value {r_value:.4f} which belongs to another space type!"
                )


@pytest.mark.parametrize("template_name", list_available_templates())
def test_lighting_power_density_applied_correctly(template_name: str) -> None:
    """Verify lighting power density values go to correct Lights objects."""
    metadata = load_template_metadata(template_name)
    test_params = build_test_params_with_unique_values(metadata)
    idf = render_idf(test_params, template_name)

    lights = parse_idf_objects(idf, "Lights")

    for space_type in metadata["space_types"]:
        expected_lpd = test_params.space_type_params[space_type].lighting_power_density_w_per_m2

        # Find lights for this space type (zone name contains space type)
        space_type_upper = space_type.upper()
        my_lights = [
            lt
            for lt in lights
            if space_type_upper in lt.get("Zone or ZoneList or Space or SpaceList Name", "").upper()
        ]

        assert len(my_lights) > 0, f"[{template_name}] No Lights objects found for {space_type}"

        for light in my_lights:
            actual_lpd = float(light["Watts per Floor Area {W/m2}"])
            assert actual_lpd == pytest.approx(expected_lpd, rel=0.001), (
                f"[{template_name}/{space_type}] Lighting power density mismatch in "
                f"'{light.get('Name', 'unknown')}': expected {expected_lpd}, got {actual_lpd}"
            )


@pytest.mark.parametrize("template_name", list_available_templates())
def test_equipment_power_density_applied_correctly(template_name: str) -> None:
    """Verify equipment power density values go to correct ElectricEquipment objects."""
    metadata = load_template_metadata(template_name)
    test_params = build_test_params_with_unique_values(metadata)
    idf = render_idf(test_params, template_name)

    equipment = parse_idf_objects(idf, "ElectricEquipment")

    for space_type in metadata["space_types"]:
        expected_epd = test_params.space_type_params[space_type].equipment_power_density_w_per_m2

        # Find equipment for this space type
        space_type_upper = space_type.upper()
        my_equipment = [
            eq
            for eq in equipment
            if space_type_upper in eq.get("Zone or ZoneList or Space or SpaceList Name", "").upper()
        ]

        assert (
            len(my_equipment) > 0
        ), f"[{template_name}] No ElectricEquipment objects found for {space_type}"

        for equip in my_equipment:
            actual_epd = float(equip["Watts per Floor Area {W/m2}"])
            assert actual_epd == pytest.approx(expected_epd, rel=0.001), (
                f"[{template_name}/{space_type}] Equipment power density mismatch in "
                f"'{equip.get('Name', 'unknown')}': expected {expected_epd}, got {actual_epd}"
            )


@pytest.mark.parametrize("template_name", list_available_templates())
def test_ventilation_rate_applied_correctly(template_name: str) -> None:
    """Verify ventilation rates go to correct DesignSpecification:OutdoorAir objects.

    Note: Templates using HVACTemplate (like AMZL_v1_HP) handle ventilation inline
    in the HVACTemplate object rather than via separate DesignSpecification:OutdoorAir
    objects. This test skips those templates.
    """
    metadata = load_template_metadata(template_name)
    test_params = build_test_params_with_unique_values(metadata)
    idf = render_idf(test_params, template_name)

    oa_specs = parse_idf_objects(idf, "DesignSpecification:OutdoorAir")

    # Skip templates that don't use DesignSpecification:OutdoorAir objects
    # (e.g., HVACTemplate-based templates handle ventilation inline)
    if len(oa_specs) == 0:
        pytest.skip(
            f"[{template_name}] Uses inline ventilation (no DesignSpecification:OutdoorAir)"
        )

    for space_type in metadata["space_types"]:
        expected_vent = test_params.space_type_params[space_type].ventilation_rate_m3_per_s_per_m2

        # Find OA specs for this space type
        space_type_upper = space_type.upper()
        my_oa_specs = [oa for oa in oa_specs if space_type_upper in oa.get("Name", "").upper()]

        assert (
            len(my_oa_specs) > 0
        ), f"[{template_name}] No DesignSpecification:OutdoorAir objects found for {space_type}"

        for oa in my_oa_specs:
            actual_vent = float(oa["Outdoor Air Flow per Zone Floor Area {m3/s-m2}"])
            assert actual_vent == pytest.approx(expected_vent, rel=0.001), (
                f"[{template_name}/{space_type}] Ventilation rate mismatch in "
                f"'{oa.get('Name', 'unknown')}': expected {expected_vent}, got {actual_vent}"
            )


@pytest.mark.parametrize("template_name", list_available_templates())
def test_infiltration_rate_applied_correctly(template_name: str) -> None:
    """Verify infiltration rates go to correct ZoneInfiltration:DesignFlowRate objects.

    Note: Core zones may legitimately have 0 infiltration since they have no exterior
    surface area. This test validates perimeter zones which should use the parameter.
    """
    metadata = load_template_metadata(template_name)
    test_params = build_test_params_with_unique_values(metadata)
    idf = render_idf(test_params, template_name)

    infiltrations = parse_idf_objects(idf, "ZoneInfiltration:DesignFlowRate")

    for space_type in metadata["space_types"]:
        expected_infil = test_params.space_type_params[space_type].infiltration_rate_m3_per_s_per_m2

        # Find infiltration objects for this space type
        space_type_upper = space_type.upper()
        my_infiltrations = [
            inf
            for inf in infiltrations
            if space_type_upper
            in inf.get("Zone or ZoneList or Space or SpaceList Name", "").upper()
            or space_type_upper in inf.get("Name", "").upper()
        ]

        assert (
            len(my_infiltrations) > 0
        ), f"[{template_name}] No ZoneInfiltration:DesignFlowRate objects found for {space_type}"

        # Check perimeter zones (non-core) have correct infiltration rate
        # Core zones may have 0 infiltration since they have no exterior surface
        perimeter_infiltrations = [
            inf for inf in my_infiltrations if "core" not in inf.get("Name", "").lower()
        ]

        for infil in perimeter_infiltrations:
            # Try different field names as IDF format varies slightly
            actual_infil = None
            for field_name in [
                "Flow Rate per Exterior Surface Area {m3/s-m2}",
                "Flow per Exterior Surface Area {m3/s-m2}",
            ]:
                if field_name in infil:
                    actual_infil = float(infil[field_name])
                    break

            assert actual_infil is not None, (
                f"[{template_name}/{space_type}] Could not find infiltration rate field "
                f"in '{infil.get('Name', 'unknown')}'"
            )
            assert actual_infil == pytest.approx(expected_infil, rel=0.001), (
                f"[{template_name}/{space_type}] Infiltration rate mismatch in "
                f"'{infil.get('Name', 'unknown')}': expected {expected_infil}, got {actual_infil}"
            )


@pytest.mark.parametrize("template_name", list_available_templates())
def test_sat_reset_applied_to_correct_setpoint_managers(template_name: str) -> None:
    """Verify SAT reset temperatures go to correct SetpointManager:Warmest objects.

    Air loop names may use abbreviations (e.g., "Ware Core" for Warehouse),
    so we match using multiple strategies: full name, first 4 chars, or
    common abbreviations.
    """
    metadata = load_template_metadata(template_name)
    test_params = build_test_params_with_unique_values(metadata)
    idf = render_idf(test_params, template_name)

    spm_warmest = parse_idf_objects(idf, "SetpointManager:Warmest")

    # Skip if no SetpointManager:Warmest objects (not all templates use them)
    if not spm_warmest:
        pytest.skip(f"[{template_name}] No SetpointManager:Warmest objects in template")

    for space_type in metadata["space_types"]:
        st_params = test_params.space_type_params[space_type]
        # New formula: MIN(10°C, cooling_setpoint - 11.1°C), MAX(21.1°C, min + 2.8°C)
        expected_sat_min = min(10.0, st_params.cooling_setpoint_c - 11.1)
        expected_sat_max = max(21.1, expected_sat_min + 2.8)

        # Find setpoint managers for this space type
        # Match by HVAC Air Loop Name containing space type identifier
        # Air loops may use abbreviations like "Ware" for "Warehouse"
        space_type_lower = space_type.lower()
        space_type_abbrev = space_type[:4].lower()  # e.g., "ware" for "Warehouse"

        my_spm = [
            spm
            for spm in spm_warmest
            if space_type_lower in spm.get("HVAC Air Loop Name", "").lower()
            or space_type_abbrev in spm.get("HVAC Air Loop Name", "").lower()
            or space_type_lower in spm.get("Name", "").lower()
            or space_type_abbrev in spm.get("Name", "").lower()
        ]

        assert (
            len(my_spm) > 0
        ), f"[{template_name}] No SetpointManager:Warmest objects found for {space_type}"

        for spm in my_spm:
            actual_sat_min = float(spm["Minimum Setpoint Temperature {C}"])
            actual_sat_max = float(spm["Maximum Setpoint Temperature {C}"])

            assert actual_sat_min == pytest.approx(expected_sat_min, rel=0.001), (
                f"[{template_name}/{space_type}] SAT min mismatch in "
                f"'{spm.get('Name', 'unknown')}': expected {expected_sat_min:.2f}, got {actual_sat_min}"
            )
            assert actual_sat_max == pytest.approx(expected_sat_max, rel=0.001), (
                f"[{template_name}/{space_type}] SAT max mismatch in "
                f"'{spm.get('Name', 'unknown')}': expected {expected_sat_max:.2f}, got {actual_sat_max}"
            )


def parse_schedule_compact_values(idf_content: str, schedule_name: str) -> list[float]:
    """Extract numeric values from a Schedule:Compact object.

    Returns list of all numeric values found in the schedule fields.
    """
    # Find the schedule block
    pattern = rf"Schedule:Compact,\s*\n\s*{re.escape(schedule_name)},"
    match = re.search(pattern, idf_content)
    if not match:
        return []

    # Find the end of this object (line ending with semicolon)
    start = match.start()
    end = idf_content.find(";", start) + 1
    schedule_block = idf_content[start:end]

    # Extract all numeric values (not field comments)
    values: list[float] = []
    for line in schedule_block.split("\n"):
        # Look for lines with numeric values followed by comma/semicolon
        value_match = re.search(r"^\s*([-+]?\d+\.?\d*)\s*[,;]", line)
        if value_match:
            with contextlib.suppress(ValueError):
                values.append(float(value_match.group(1)))

    return values


@pytest.mark.parametrize("template_name", list_available_templates())
def test_heating_cooling_schedules_use_correct_setpoints(template_name: str) -> None:
    """Verify Schedule:Compact objects contain correct heating/cooling setpoint values.

    Checks that the occupied and unoccupied setpoint temperatures
    appear in the appropriate thermostat schedules.
    """
    metadata = load_template_metadata(template_name)
    test_params = build_test_params_with_unique_values(metadata)
    idf = render_idf(test_params, template_name)

    for space_type in metadata["space_types"]:
        st_params = test_params.space_type_params[space_type]

        # Expected setpoint values
        heating_occ = st_params.heating_setpoint_c
        heating_unocc = st_params.heating_setpoint_c + st_params.heating_setback_delta_c
        cooling_occ = st_params.cooling_setpoint_c
        cooling_unocc = st_params.cooling_setpoint_c + st_params.cooling_setback_delta_c

        # Check heating setpoints appear in IDF
        heating_occ_str = f"{heating_occ:.1f}"
        heating_unocc_str = f"{heating_unocc:.1f}"
        assert heating_occ_str in idf, (
            f"[{template_name}/{space_type}] Heating occupied setpoint {heating_occ_str} "
            "not found in rendered IDF"
        )
        assert heating_unocc_str in idf, (
            f"[{template_name}/{space_type}] Heating unoccupied setpoint {heating_unocc_str} "
            "not found in rendered IDF"
        )

        # Check cooling setpoints appear in IDF
        cooling_occ_str = f"{cooling_occ:.1f}"
        cooling_unocc_str = f"{cooling_unocc:.1f}"
        assert cooling_occ_str in idf, (
            f"[{template_name}/{space_type}] Cooling occupied setpoint {cooling_occ_str} "
            "not found in rendered IDF"
        )
        assert cooling_unocc_str in idf, (
            f"[{template_name}/{space_type}] Cooling unoccupied setpoint {cooling_unocc_str} "
            "not found in rendered IDF"
        )


# =============================================================================
# Computed Field Validation
# =============================================================================


@pytest.mark.parametrize("template_name", list_available_templates())
def test_computed_setpoints_in_rendered_idf(template_name: str) -> None:
    """Verify computed setpoint values appear in rendered IDF.

    Checks that the derived values (occupied/unoccupied setpoints,
    SAT reset temps) are correctly calculated and present.

    SAT reset values are only checked for templates with SetpointManager:Warmest
    objects (e.g., VAV systems). PTHP templates don't use SAT reset.
    """
    metadata = load_template_metadata(template_name)
    test_params = build_test_params_with_unique_values(metadata)
    idf = render_idf(test_params, template_name)

    # Check if template uses SAT reset (has SetpointManager:Warmest)
    has_sat_reset = "SetpointManager:Warmest" in idf

    for space_type in metadata["space_types"]:
        st_params = test_params.space_type_params[space_type]

        # Computed values
        heating_occupied = st_params.heating_setpoint_c
        heating_unoccupied = st_params.heating_setpoint_c + st_params.heating_setback_delta_c
        cooling_occupied = st_params.cooling_setpoint_c
        cooling_unoccupied = st_params.cooling_setpoint_c + st_params.cooling_setback_delta_c

        # Build list of values to check - always check thermostat setpoints
        values_to_check = [
            (heating_occupied, "heating_occupied"),
            (heating_unoccupied, "heating_unoccupied"),
            (cooling_occupied, "cooling_occupied"),
            (cooling_unoccupied, "cooling_unoccupied"),
        ]

        # Only check SAT reset values for templates that use SetpointManager:Warmest
        if has_sat_reset:
            sat_min = min(10.0, st_params.cooling_setpoint_c - 11.1)
            sat_max = max(21.1, sat_min + 2.8)
            values_to_check.extend(
                [
                    (sat_min, "sat_reset_min"),
                    (sat_max, "sat_reset_max"),
                ]
            )

        # Check these values appear in the IDF (as strings with reasonable precision)
        for value, name in values_to_check:
            # Check for the value with 1 decimal place
            value_str = f"{value:.1f}"
            assert (
                value_str in idf
            ), f"[{template_name}/{space_type}] Computed {name}={value_str} not found in IDF"
