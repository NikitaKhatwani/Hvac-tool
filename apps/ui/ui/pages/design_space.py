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
