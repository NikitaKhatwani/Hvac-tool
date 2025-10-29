"""Design space exploration page with parameter sliders."""

import streamlit as st

from ui.client import APIClient


def render_design_space() -> None:
    """Render the design space exploration page."""
    st.title("🏗️ Design Space Explorer")
    st.markdown("Adjust building parameters and submit a simulation run.")

    # Initialize API client
    client = APIClient()

    # Check API health
    try:
        health = client.health_check()
        if health.get("status") != "healthy":
            st.warning(f"API status: {health.get('status')}")
    except Exception as e:
        st.error(f"Cannot connect to API: {e}")
        return

    # Create form for parameters
    with st.form("simulation_params"):
        st.subheader("Weather & Location")

        # Weather file selection
        col_weather1, col_weather2 = st.columns([3, 1])

        with col_weather1:
            # Check if weather service is available
            try:
                weather_files = client.search_weather_files(limit=100)
                weather_available = True
            except Exception:
                weather_available = False
                weather_files = []

            if weather_available and weather_files:
                # Create options for dropdown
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
                    format_func=lambda x: weather_options[x],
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
            st.markdown("**Quick Actions**")
            if st.form_submit_button("🌦️ Browse Weather Files", type="secondary"):
                st.info(
                    "💡 Use the 'Weather Files' page in the sidebar to browse and select weather files."
                )

        st.divider()

        st.subheader("Building Geometry")

        col1, col2 = st.columns(2)

        with col1:
            floor_area = st.slider(
                "Floor Area (m²)",
                min_value=100.0,
                max_value=5000.0,
                value=1000.0,
                step=100.0,
            )

            window_to_wall_ratio = st.slider(
                "Window-to-Wall Ratio",
                min_value=0.1,
                max_value=0.9,
                value=0.3,
                step=0.05,
            )

            aspect_ratio = st.slider(
                "Aspect Ratio (Length/Width)",
                min_value=1.0,
                max_value=4.0,
                value=1.5,
                step=0.1,
            )

            orientation = st.slider(
                "Orientation (degrees)",
                min_value=0.0,
                max_value=360.0,
                value=0.0,
                step=15.0,
            )

        with col2:
            wall_u_value = st.slider(
                "Wall U-Value (W/m²K)",
                min_value=0.1,
                max_value=2.0,
                value=0.5,
                step=0.1,
            )

            roof_u_value = st.slider(
                "Roof U-Value (W/m²K)",
                min_value=0.1,
                max_value=2.0,
                value=0.3,
                step=0.1,
            )

            window_u_value = st.slider(
                "Window U-Value (W/m²K)",
                min_value=1.0,
                max_value=5.0,
                value=2.0,
                step=0.2,
            )

            window_shgc = st.slider(
                "Window SHGC",
                min_value=0.2,
                max_value=0.9,
                value=0.4,
                step=0.05,
            )

        st.subheader("HVAC Systems")

        col3, col4 = st.columns(2)

        with col3:
            hvac_cop = st.slider(
                "HVAC COP",
                min_value=2.0,
                max_value=5.0,
                value=3.0,
                step=0.1,
            )

        with col4:
            ventilation_rate = st.slider(
                "Ventilation Rate (L/s/person)",
                min_value=5.0,
                max_value=20.0,
                value=10.0,
                step=1.0,
            )

        # Submit button
        submitted = st.form_submit_button("▶️ Run Simulation", type="primary")

        if submitted:
            # Build params dictionary
            params = {
                "floor_area": floor_area,
                "window_to_wall_ratio": window_to_wall_ratio,
                "aspect_ratio": aspect_ratio,
                "orientation": orientation,
                "wall_u_value": wall_u_value,
                "roof_u_value": roof_u_value,
                "window_u_value": window_u_value,
                "window_shgc": window_shgc,
                "hvac_cop": hvac_cop,
                "ventilation_rate": ventilation_rate,
                "climate_zone": "5A",
                "building_type": "office",
            }

            # Add weather file if selected
            if selected_weather:
                params["weather_file_id"] = selected_weather
            else:
                st.error("No weather file selected. Please ensure weather files are available.")
                st.stop()

            try:
                with st.spinner("Submitting simulation..."):
                    result = client.create_run(params)

                st.success(f"✅ Simulation submitted! Run ID: {result['id']}")
                st.json(result)

                # Store run ID in session state for results page
                st.session_state["last_run_id"] = result["id"]

            except Exception as e:
                st.error(f"Failed to submit simulation: {e}")

    # Show current session info
    if "last_run_id" in st.session_state:
        st.info(
            f"💡 Last submitted run: {st.session_state['last_run_id']}\n\n"
            "Go to 'Results' page to view status and results."
        )
