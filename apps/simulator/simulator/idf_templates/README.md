# IDF Templates

This directory contains Jinja2-templated EnergyPlus IDF files for building energy simulation.

## Template Structure

Each template consists of two files:

1. **`{template_name}.idf`** - The Jinja2-templated EnergyPlus input file
2. **`{template_name}_metadata.json`** - Metadata defining space types and default parameters

## Creating a New Template

### 1. Create the Metadata File

Create `{template_name}_metadata.json` with the following structure:

```json
{
  "template_name": "MyTemplate_v1",
  "description": "Description of your building type",
  "space_types": ["Office", "Warehouse"],
  "zone_space_type_mapping": {
    "Zone_1_abc123": "Office",
    "Zone_2_def456": "Warehouse"
  },
  "default_params": {
    "Office": {
      "roof_u_value_w_per_m2_k": 0.25,
      "wall_u_value_w_per_m2_k": 0.35,
      "lighting_power_density_w_per_m2": 11.0,
      "equipment_power_density_w_per_m2": 12.0,
      "infiltration_rate_m3_per_s_per_m2": 0.0002,
      "ventilation_rate_m3_per_s_per_m2": 0.004,
      "heating_setpoint_c": 21.0,
      "heating_setback_delta_c": -3.0,
      "cooling_setpoint_c": 24.0,
      "cooling_setback_delta_c": 2.0
    },
    "Warehouse": {
      "roof_u_value_w_per_m2_k": 0.35,
      "wall_u_value_w_per_m2_k": 0.50,
      "lighting_power_density_w_per_m2": 7.0,
      "equipment_power_density_w_per_m2": 3.0,
      "infiltration_rate_m3_per_s_per_m2": 0.0004,
      "ventilation_rate_m3_per_s_per_m2": 0.002,
      "heating_setpoint_c": 15.5,
      "heating_setback_delta_c": -5.0,
      "cooling_setpoint_c": 27.0,
      "cooling_setback_delta_c": 3.0
    }
  }
}
```

#### Metadata Fields

| Field | Required | Description |
|-------|----------|-------------|
| `template_name` | Yes | Unique identifier for the template |
| `description` | No | Human-readable description |
| `space_types` | Yes | List of space type names used in this template |
| `zone_space_type_mapping` | Yes | Maps EnergyPlus zone names to space types |
| `default_params` | Yes | Default parameters for each space type |

### 2. Create the IDF Template

Create `{template_name}.idf` using Jinja2 syntax. The template receives these context variables:

#### Available Context Variables

**Per-Space-Type Parameters** (`space_type_params`):
```jinja2
{{ space_type_params.Office.roof_u_value_w_per_m2_k }}
{{ space_type_params.Office.wall_u_value_w_per_m2_k }}
{{ space_type_params.Office.lighting_power_density_w_per_m2 }}
{{ space_type_params.Office.equipment_power_density_w_per_m2 }}
{{ space_type_params.Office.infiltration_rate_m3_per_s_per_m2 }}
{{ space_type_params.Office.ventilation_rate_m3_per_s_per_m2 }}
{{ space_type_params.Office.heating_setpoint_c }}
{{ space_type_params.Office.heating_setback_delta_c }}
{{ space_type_params.Office.cooling_setpoint_c }}
{{ space_type_params.Office.cooling_setback_delta_c }}

! Computed setpoints (automatically calculated)
{{ space_type_params.Office.heating_setpoint_occupied_c }}
{{ space_type_params.Office.heating_setpoint_unoccupied_c }}
{{ space_type_params.Office.cooling_setpoint_occupied_c }}
{{ space_type_params.Office.cooling_setpoint_unoccupied_c }}

! Computed SAT reset temperatures for SetpointManager:Warmest
{{ space_type_params.Office.sat_reset_min_c }}  ! cooling_setpoint_c - 11.1°C
{{ space_type_params.Office.sat_reset_max_c }}  ! sat_reset_min_c + 5.5°C
```

**Building Geometry** (passed directly from params):
```jinja2
{{ floor_area_m2 }}
{{ aspect_ratio }}
{{ orientation_deg }}
```

**Fixed Constants** (set by render_idf):
```jinja2
{{ perimeter_depth }}        ! 4.0 meters
{{ floor_to_floor_height }}  ! 3.5 meters
{{ num_floors }}             ! 1
```

### 3. Template Best Practices

#### Use Descriptive Headers
Document parameters at the top of your IDF:

```
! *** PARAMETRIZED WITH JINJA2 ***
! Building Envelope (using Office space type for building-wide):
!   roof_u_value_w_per_m2_k: {{ space_type_params.Office.roof_u_value_w_per_m2_k }} W/m²·K
!   wall_u_value_w_per_m2_k: {{ space_type_params.Office.wall_u_value_w_per_m2_k }} W/m²·K
```

#### Building-Wide vs Per-Zone Parameters

Some parameters are inherently building-wide (like envelope U-values for shared constructions).
By convention, use the first space type's values for these:

```jinja2
Material:NoMass,
  Wall_Insulation,
  MediumSmooth,
  {{ 1 / space_type_params.Office.wall_u_value_w_per_m2_k }},  !- R-value
  0.9,
  0.7,
  0.7;
```

#### Per-Zone Internal Loads

For zone-specific loads, reference the appropriate space type:

```jinja2
Lights,
  Office_Zone_Lights,
  Office_Zone,
  AlwaysOn,
  Watts/Area,
  ,
  {{ space_type_params.Office.lighting_power_density_w_per_m2 }},
  ...;

Lights,
  Warehouse_Zone_Lights,
  Warehouse_Zone,
  AlwaysOn,
  Watts/Area,
  ,
  {{ space_type_params.Warehouse.lighting_power_density_w_per_m2 }},
  ...;
```

#### Mathematical Operations

Jinja2 supports math operations:

```jinja2
{{ 1 / space_type_params.Office.wall_u_value_w_per_m2_k }}  ! U to R conversion
{{ space_type_params.Office.heating_setpoint_c + space_type_params.Office.heating_setback_delta_c }}
```

## Parameter Reference

### SpaceTypeParams Fields

All fields are **required** - defaults come from the metadata file, not the code.

| Parameter | Unit | Description | Typical Office | Typical Warehouse |
|-----------|------|-------------|----------------|-------------------|
| `roof_u_value_w_per_m2_k` | W/m²·K | Roof thermal transmittance | 0.25 | 0.35 |
| `wall_u_value_w_per_m2_k` | W/m²·K | Wall thermal transmittance | 0.35 | 0.50 |
| `lighting_power_density_w_per_m2` | W/m² | Installed lighting power | 11.0 | 7.0 |
| `equipment_power_density_w_per_m2` | W/m² | Plug loads and equipment | 12.0 | 3.0 |
| `infiltration_rate_m3_per_s_per_m2` | m³/s·m² | Air leakage rate | 0.0002 | 0.0004 |
| `ventilation_rate_m3_per_s_per_m2` | m³/s·m² | Outdoor air ventilation | 0.004 | 0.002 |
| `heating_setpoint_c` | °C | Occupied heating setpoint | 21.0 | 15.5 |
| `heating_setback_delta_c` | °C | Unoccupied heating reduction | -3.0 | -5.0 |
| `cooling_setpoint_c` | °C | Occupied cooling setpoint | 24.0 | 27.0 |
| `cooling_setback_delta_c` | °C | Unoccupied cooling increase | 2.0 | 3.0 |

### Computed Fields (Auto-Generated)

These fields are automatically calculated by `render_idf` and available in templates:

| Parameter | Formula | Description | Office Example | Warehouse Example |
|-----------|---------|-------------|----------------|-------------------|
| `heating_setpoint_occupied_c` | `heating_setpoint_c` | Same as base heating setpoint | 21.0 | 15.5 |
| `heating_setpoint_unoccupied_c` | `heating_setpoint_c + heating_setback_delta_c` | Heating setback | 18.0 | 10.5 |
| `cooling_setpoint_occupied_c` | `cooling_setpoint_c` | Same as base cooling setpoint | 24.0 | 27.0 |
| `cooling_setpoint_unoccupied_c` | `cooling_setpoint_c + cooling_setback_delta_c` | Cooling setup | 26.0 | 30.0 |
| `sat_reset_min_c` | `cooling_setpoint_c - 11.1` | Minimum SAT for SetpointManager:Warmest | 12.9 | 15.9 |
| `sat_reset_max_c` | `sat_reset_min_c + 5.5` | Maximum SAT for SetpointManager:Warmest | 18.4 | 21.4 |

The SAT reset temperatures define the supply air temperature (SAT) reset range for VAV systems.
The 11.1°C offset (20°F) ensures adequate cooling capacity, and the 5.5°C range (10°F) allows
for energy-saving reset based on zone demand via the `SetpointManager:Warmest` strategy.

## Validation

The `render_idf` function validates:

1. **`space_type_params` is required** - Cannot be empty or missing
2. **All template space types must be provided** - Error if any are missing
3. **No unknown space types** - Error if extra types are passed
4. **All SpaceTypeParams fields required** - Pydantic validates completeness

## Testing Your Template

```python
from simulator.templating import render_idf, get_default_space_type_params

# Get defaults from your metadata
defaults = get_default_space_type_params("MyTemplate_v1")

# Render with defaults
params = {
    "weather_file_id": "some-uuid",
    "space_type_params": {st: p.model_dump() for st, p in defaults.items()},
}
idf_content = render_idf(params, template_name="MyTemplate_v1")

# Check output
print(idf_content[:1000])
```

## Existing Templates

| Template | Description | Space Types |
|----------|-------------|-------------|
| `AMZL_v0` | Amazon Last Mile Delivery Station | Office, Warehouse |

## Adding to UI

Templates are automatically available in the UI via the `/templates/{name}/metadata` API endpoint.
Add your template name to `AVAILABLE_TEMPLATES` in `apps/ui/ui/forms.py` to show it in the dropdown.
