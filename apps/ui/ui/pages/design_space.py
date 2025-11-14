"""Design space exploration page with parameter sliders."""

import streamlit as st

from ui.client import get_client
from ui.forms import render_simulation_parameters

"""Render the design space exploration page."""
st.title("🏗️ Design Space Explorer")
st.markdown("Adjust building parameters and submit a simulation run.")

# Initialize API client
client = get_client()

# Check API health
try:
    health = client.health_check()
    if health.get("status") != "healthy":
        st.warning(f"API status: {health.get('status')}")
except Exception as e:
    st.error(f"Cannot connect to API: {e}")

# Create form for parameters
with st.form("simulation_params"):
    params = render_simulation_parameters(client)

    # Submit button
    submitted = st.form_submit_button("▶️ Run Simulation", type="primary")

    if submitted:
        if params is None:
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
