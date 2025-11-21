"""Results visualization page."""

import streamlit as st

from ui.client import get_client
from ui.results_display import render_results

"""Render the results visualization page."""
st.title("📊 Simulation Results")

client = get_client()

# Run ID input
run_id = st.text_input(
    "Run ID",
    value=st.session_state.get("last_run_id", ""),
    help="Enter a run ID to view results",
)

if not run_id:
    st.info("👆 Enter a run ID above or submit a simulation from the Simulation page.")
    st.stop()

try:
    # Fetch run data
    with st.spinner("Loading run data..."):
        run = client.get_run(run_id)

    # Display status
    status = run.get("status", "unknown")
    status_colors = {
        "completed": "🟢",
        "running": "🟡",
        "pending": "⚪",
        "failed": "🔴",
    }
    st.subheader(f"Status: {status_colors.get(status, '⚪')} {status.upper()}")

    # Show metadata
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Created", run.get("created_at", "N/A")[:19])
    with col2:
        st.metric(
            "Runtime",
            f"{run.get('runtime_seconds', 0):.1f}s" if run.get("runtime_seconds") else "N/A",
        )
    with col3:
        st.metric("User", run.get("user", "anonymous"))

    # Show parameters
    with st.expander("📋 Simulation Parameters", expanded=False):
        st.json(run.get("params", {}))

    # Show error if failed
    if status == "failed":
        st.error(f"Error: {run.get('error_message', 'Unknown error')}")

    # Only show results if completed
    if status != "completed":
        st.info(f"Simulation is {status}. Results will appear when completed.")
        st.stop()

    st.divider()

    # Render results using shared component
    render_results(run, client, run_id)

except Exception as e:
    st.error(f"Failed to load run: {e}")
