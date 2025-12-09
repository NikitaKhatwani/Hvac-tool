"""Shared form components for Streamlit UI."""

from typing import Any

import streamlit as st

from core.config import get_settings
from ui.client import APIClient

settings = get_settings()

# Default template to use when API is unavailable
DEFAULT_TEMPLATE = "AMZL_v0"


def get_available_templates(client: APIClient) -> list[str]:
    """Fetch available templates from API with caching.

    Args:
        client: API client instance

    Returns:
        List of available template names, falls back to default if API unavailable
    """
    # Cache in session state to avoid repeated API calls
    if "available_templates" not in st.session_state:
        try:
            st.session_state.available_templates = client.list_templates()
        except Exception:
            st.session_state.available_templates = [DEFAULT_TEMPLATE]
    return st.session_state.available_templates  # type: ignore[no-any-return]


def render_space_type_params(
    space_type: str, defaults: dict[str, Any] | None = None
) -> dict[str, Any]:
    """
    Render parameter sliders for a single space type.

    Args:
        space_type: Name of the space type (e.g., "Office", "Warehouse")
        defaults: Default values from template metadata

    Returns:
        Dictionary of parameters for this space type
    """
    # Use space_type as prefix for unique keys
    key_prefix = space_type.lower()

    # Get default values (fallback to hardcoded if not provided)
    d = defaults or {}

    st.markdown("#### Building Envelope")
    col1, col2 = st.columns(2)

    with col1:
        roof_u_value = st.slider(
            "Roof U-Value (W/m\u00b2\u00b7K)",
            min_value=0.1,
            max_value=1.5,
            value=d.get("roof_u_value_w_per_m2_k", 0.3),
            step=0.05,
            help="Thermal transmittance of the roof assembly",
            key=f"{key_prefix}_roof_u",
        )

    with col2:
        wall_u_value = st.slider(
            "Wall U-Value (W/m\u00b2\u00b7K)",
            min_value=0.1,
            max_value=2.0,
            value=d.get("wall_u_value_w_per_m2_k", 0.5),
            step=0.05,
            help="Thermal transmittance of the wall assembly",
            key=f"{key_prefix}_wall_u",
        )

    st.markdown("#### Internal Loads")
    col3, col4 = st.columns(2)

    with col3:
        lighting_power = st.slider(
            "Lighting Power Density (W/m\u00b2)",
            min_value=1.0,
            max_value=20.0,
            value=d.get("lighting_power_density_w_per_m2", 10.0),
            step=0.5,
            help="Lighting power per unit floor area",
            key=f"{key_prefix}_lighting",
        )

    with col4:
        equipment_power = st.slider(
            "Equipment Power Density (W/m\u00b2)",
            min_value=1.0,
            max_value=30.0,
            value=d.get("equipment_power_density_w_per_m2", 10.0),
            step=1.0,
            help="Plug loads and equipment power per unit floor area",
            key=f"{key_prefix}_equipment",
        )

    st.markdown("#### Ventilation & Infiltration")
    col5, col6 = st.columns(2)

    with col5:
        infiltration_rate = st.slider(
            "Infiltration Rate (m\u00b3/s\u00b7m\u00b2 exterior)",
            min_value=0.0001,
            max_value=0.001,
            value=d.get("infiltration_rate_m3_per_s_per_m2", 0.0003),
            step=0.0001,
            format="%.4f",
            help="Air leakage per unit exterior surface area",
            key=f"{key_prefix}_infiltration",
        )

    with col6:
        ventilation_rate = st.slider(
            "Ventilation Rate (m\u00b3/s\u00b7m\u00b2)",
            min_value=0.0001,
            max_value=0.01,
            value=d.get("ventilation_rate_m3_per_s_per_m2", 0.003),
            step=0.0001,
            format="%.4f",
            help="Outdoor air ventilation per unit floor area",
            key=f"{key_prefix}_ventilation",
        )

    st.markdown("#### HVAC Setpoints")
    col7, col8 = st.columns(2)

    with col7:
        heating_setpoint = st.slider(
            "Heating Setpoint (\u00b0C)",
            min_value=16.0,
            max_value=24.0,
            value=d.get("heating_setpoint_c", 21.0),
            step=0.5,
            help="Occupied heating setpoint temperature",
            key=f"{key_prefix}_heating_sp",
        )

        heating_setback = st.slider(
            "Heating Setback \u0394 (\u00b0C)",
            min_value=-8.0,
            max_value=0.0,
            value=d.get("heating_setback_delta_c", -5.0),
            step=0.5,
            help="Temperature reduction during unoccupied hours (typically negative)",
            key=f"{key_prefix}_heating_sb",
        )

    with col8:
        cooling_setpoint = st.slider(
            "Cooling Setpoint (\u00b0C)",
            min_value=21.0,
            max_value=27.0,
            value=d.get("cooling_setpoint_c", 24.0),
            step=0.5,
            help="Occupied cooling setpoint temperature",
            key=f"{key_prefix}_cooling_sp",
        )

        cooling_setback = st.slider(
            "Cooling Setback \u0394 (\u00b0C)",
            min_value=0.0,
            max_value=6.0,
            value=d.get("cooling_setback_delta_c", 3.0),
            step=0.5,
            help="Temperature increase during unoccupied hours (typically positive)",
            key=f"{key_prefix}_cooling_sb",
        )

    return {
        "roof_u_value_w_per_m2_k": roof_u_value,
        "wall_u_value_w_per_m2_k": wall_u_value,
        "lighting_power_density_w_per_m2": lighting_power,
        "equipment_power_density_w_per_m2": equipment_power,
        "infiltration_rate_m3_per_s_per_m2": infiltration_rate,
        "ventilation_rate_m3_per_s_per_m2": ventilation_rate,
        "heating_setpoint_c": heating_setpoint,
        "heating_setback_delta_c": heating_setback,
        "cooling_setpoint_c": cooling_setpoint,
        "cooling_setback_delta_c": cooling_setback,
    }


def render_simulation_parameters(client: APIClient) -> dict[str, Any] | None:
    """
    Render the simulation parameter form with per-space-type tabs.

    Args:
        client: API client for weather file lookup

    Returns:
        Dictionary of parameters if form is submitted, None otherwise
    """
    # Template selection
    st.subheader("Building Template")

    available_templates = get_available_templates(client)
    selected_template = st.selectbox(
        "Template",
        options=available_templates,
        index=0,
        help="Select the building template to use for simulation",
        key="template_selector",
    )

    # Fetch template metadata
    template_metadata: dict[str, Any] = {}
    space_types: list[str] = []
    default_params: dict[str, dict[str, Any]] = {}
    template_readme: str | None = None

    try:
        template_metadata = client.get_template_metadata(selected_template)
        space_types = template_metadata.get("space_types", [])
        default_params = template_metadata.get("default_params", {})
        template_readme = template_metadata.get("readme")
    except Exception as e:
        st.warning(f"Could not load template metadata: {e}")
        # Fallback to hardcoded values
        space_types = ["Office", "Warehouse"]

    # Display template readme in expander if available
    if template_readme:
        with st.expander("ℹ️ Template Assumptions", expanded=False):
            st.markdown(template_readme)

    st.divider()
    st.subheader("Weather & Location")

    # Weather file selection
    col_weather1, col_weather2 = st.columns([3, 1])

    with col_weather1:
        try:
            weather_files = client.search_weather_files(limit=100)
            weather_available = True
        except Exception:
            weather_available = False
            weather_files = []

        # Apply simplified mode: show curated list of representative climates
        if settings.ui_simplified_mode and weather_files:
            # Preferred cities for demo: hot/humid, mild, cold
            preferred_cities = ["Phoenix", "Chicago", "Miami"]
            filtered = [
                wf for wf in weather_files if any(city in wf["city"] for city in preferred_cities)
            ]
            weather_files = filtered if filtered else weather_files[:3]

        if weather_available and weather_files:
            weather_options = {}
            for wf in weather_files:
                display_name = f"{wf['city']}, {wf['country']} ({wf['climate_zone']})"
                weather_options[wf["id"]] = display_name

            # Determine default index
            default_index = 0
            if "selected_weather_id" in st.session_state:
                weather_keys = list(weather_options.keys())
                if st.session_state["selected_weather_id"] in weather_keys:
                    default_index = weather_keys.index(st.session_state["selected_weather_id"])

            selected_weather = st.selectbox(
                "Weather File",
                options=list(weather_options.keys()),
                format_func=lambda x: weather_options[x],  # pyright: ignore[reportUnknownLambdaType]
                index=default_index,
                help="Select a weather file for the simulation. Go to Weather Files page to browse or upload custom files.",
            )
        else:
            st.warning(
                "\u26a0\ufe0f Weather service not available or no weather files found.\n\n"
                "Make sure the weather service is running and weather files are uploaded."
            )
            selected_weather = None

    with col_weather2:
        if not settings.ui_simplified_mode:
            st.markdown("**Quick Actions**")
            if st.form_submit_button("Browse Weather Files", type="secondary"):
                st.info(
                    "Use the 'Weather Files' page in the sidebar to browse and select weather files."
                )

    # Design Day Selection
    st.markdown("### Design Days")
    st.markdown("Select design conditions for HVAC sizing calculations.")

    # Fetch design days for selected weather file
    heating_design_days: list[str] = []
    cooling_design_days: list[str] = []

    if selected_weather:
        try:
            design_days_data = client.get_design_days(selected_weather)
            heating_options = design_days_data.get("heating", [])
            cooling_options = design_days_data.get("cooling", [])
            defaults = design_days_data.get("defaults", {})

            if heating_options or cooling_options:
                col_dd1, col_dd2 = st.columns(2)

                with col_dd1:
                    # Build heating options
                    heating_choices = [dd["condition_type"] for dd in heating_options]
                    default_heating = defaults.get("heating", [])
                    # Filter defaults to only include available options
                    default_heating_indices = [
                        i for i, c in enumerate(heating_choices) if c in default_heating
                    ]

                    if heating_choices:
                        selected_heating = st.multiselect(
                            "Heating Design Days",
                            options=heating_choices,
                            default=[heating_choices[i] for i in default_heating_indices]
                            if default_heating_indices
                            else [heating_choices[0]]
                            if heating_choices
                            else [],
                            help="Select one or more heating design conditions (default: 99% DB)",
                        )
                        heating_design_days = selected_heating

                with col_dd2:
                    # Build cooling options
                    cooling_choices = [dd["condition_type"] for dd in cooling_options]
                    default_cooling = defaults.get("cooling", [])
                    # Filter defaults to only include available options
                    default_cooling_indices = [
                        i for i, c in enumerate(cooling_choices) if c in default_cooling
                    ]

                    if cooling_choices:
                        selected_cooling = st.multiselect(
                            "Cooling Design Days",
                            options=cooling_choices,
                            default=[cooling_choices[i] for i in default_cooling_indices]
                            if default_cooling_indices
                            else [cooling_choices[0]]
                            if cooling_choices
                            else [],
                            help="Select one or more cooling design conditions (default: 1% DB)",
                        )
                        cooling_design_days = selected_cooling
            else:
                st.info("No design day data available for this weather file.")

        except Exception as e:
            st.warning(f"Could not load design days: {e}")
            st.info("Using default design days (99% heating, 1% cooling).")

    st.divider()

    # Space type tabs
    st.subheader("Space Type Parameters")
    st.caption("Configure parameters separately for each space type in your building.")

    if not space_types:
        st.error("No space types defined for this template.")
        return None

    tabs = st.tabs(space_types)

    space_type_params: dict[str, dict[str, Any]] = {}

    for tab, space_type in zip(tabs, space_types, strict=True):
        with tab:
            # Pass defaults from template metadata
            st_defaults = default_params.get(space_type, {})
            space_type_params[space_type] = render_space_type_params(space_type, st_defaults)

    # Build params dictionary
    if selected_weather is None:
        return None

    params: dict[str, Any] = {
        "weather_file_id": selected_weather,
        "space_type_params": space_type_params,
    }

    # Add design day selections if any were made
    if heating_design_days:
        params["heating_design_days"] = heating_design_days
    if cooling_design_days:
        params["cooling_design_days"] = cooling_design_days

    return params
