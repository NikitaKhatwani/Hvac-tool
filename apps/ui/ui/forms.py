"""Shared form components for Streamlit UI."""

from typing import Any

import streamlit as st

from core.config import get_settings
from ui.client import APIClient

settings = get_settings()


def render_simulation_parameters(client: APIClient) -> dict[str, Any] | None:
    """
    Render the simulation parameter form.

    Args:
        client: API client for weather file lookup

    Returns:
        Dictionary of parameters if form is submitted, None otherwise
    """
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

        # Apply simplified mode: limit to 3 weather files
        if settings.ui_simplified_mode and weather_files:
            weather_files = weather_files[:3]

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
                "⚠️ Weather service not available or no weather files found.\n\n"
                "Make sure the weather service is running and weather files are uploaded."
            )
            selected_weather = None

    with col_weather2:
        if not settings.ui_simplified_mode:
            st.markdown("**Quick Actions**")
            if st.form_submit_button("🌦️ Browse Weather Files", type="secondary"):
                st.info(
                    "💡 Use the 'Weather Files' page in the sidebar to browse and select weather files."
                )

    st.divider()

    st.subheader("Building Envelope")

    col1, col2 = st.columns(2)

    with col1:
        roof_u_value_w_per_m2_k = st.slider(
            "Roof U-Value (W/m²·K)",
            min_value=0.1,
            max_value=1.5,
            value=0.3,
            step=0.05,
            help="Thermal transmittance of the roof assembly",
        )

    with col2:
        wall_u_value_w_per_m2_k = st.slider(
            "Wall U-Value (W/m²·K)",
            min_value=0.1,
            max_value=2.0,
            value=0.5,
            step=0.05,
            help="Thermal transmittance of the wall assembly",
        )

    st.divider()

    st.subheader("Internal Loads")

    col3, col4 = st.columns(2)

    with col3:
        lighting_power_density_w_per_m2 = st.slider(
            "Lighting Power Density (W/m²)",
            min_value=5.0,
            max_value=20.0,
            value=10.0,
            step=0.5,
            help="Lighting power per unit floor area",
        )

    with col4:
        equipment_power_density_w_per_m2 = st.slider(
            "Equipment Power Density (W/m²)",
            min_value=5.0,
            max_value=30.0,
            value=10.0,
            step=1.0,
            help="Plug loads and equipment power per unit floor area",
        )

    st.divider()

    st.subheader("Ventilation & Infiltration")

    col5, col6 = st.columns(2)

    with col5:
        infiltration_rate_m3_per_s_per_m2 = st.slider(
            "Infiltration Rate (m³/s·m² exterior)",
            min_value=0.0001,
            max_value=0.001,
            value=0.0003,
            step=0.0001,
            format="%.4f",
            help="Air leakage per unit exterior surface area",
        )

    with col6:
        ventilation_rate_m3_per_s_per_m2 = st.slider(
            "Ventilation Rate (m³/s·m²)",
            min_value=0.001,
            max_value=0.01,
            value=0.003,
            step=0.0005,
            format="%.4f",
            help="Outdoor air ventilation per unit floor area",
        )

    st.divider()

    st.subheader("HVAC Setpoints")

    col7, col8 = st.columns(2)

    with col7:
        heating_setpoint_c = st.slider(
            "Heating Setpoint (°C)",
            min_value=16.0,
            max_value=24.0,
            value=21.0,
            step=0.5,
            help="Occupied heating setpoint temperature",
        )

        heating_setback_delta_c = st.slider(
            "Heating Setback Δ (°C)",
            min_value=-8.0,
            max_value=0.0,
            value=-5.0,
            step=0.5,
            help="Temperature reduction during unoccupied hours (typically negative)",
        )

    with col8:
        cooling_setpoint_c = st.slider(
            "Cooling Setpoint (°C)",
            min_value=21.0,
            max_value=27.0,
            value=24.0,
            step=0.5,
            help="Occupied cooling setpoint temperature",
        )

        cooling_setback_delta_c = st.slider(
            "Cooling Setback Δ (°C)",
            min_value=0.0,
            max_value=6.0,
            value=3.0,
            step=0.5,
            help="Temperature increase during unoccupied hours (typically positive)",
        )

    # Build params dictionary
    if selected_weather is None:
        return None

    params = {
        "roof_u_value_w_per_m2_k": roof_u_value_w_per_m2_k,
        "wall_u_value_w_per_m2_k": wall_u_value_w_per_m2_k,
        "lighting_power_density_w_per_m2": lighting_power_density_w_per_m2,
        "equipment_power_density_w_per_m2": equipment_power_density_w_per_m2,
        "infiltration_rate_m3_per_s_per_m2": infiltration_rate_m3_per_s_per_m2,
        "ventilation_rate_m3_per_s_per_m2": ventilation_rate_m3_per_s_per_m2,
        "heating_setpoint_c": heating_setpoint_c,
        "heating_setback_delta_c": heating_setback_delta_c,
        "cooling_setpoint_c": cooling_setpoint_c,
        "cooling_setback_delta_c": cooling_setback_delta_c,
        "weather_file_id": selected_weather,
    }

    return params
