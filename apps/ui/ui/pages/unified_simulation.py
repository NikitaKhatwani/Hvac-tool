"""Unified simulation page showing the complete workflow on a single page."""

import streamlit as st

from ui.client import get_client
from ui.forms import render_simulation_parameters
from ui.progress import poll_simulation_progress
from ui.results_display import render_results

st.title("⚡ Amazon Quest")
st.caption("**Q**uick **U**tility & **E**quipment **S**izing **T**ool")
st.markdown("---")

# Initialize API client
client = get_client()

# Check API health
try:
    health = client.health_check()
    if health.get("status") != "healthy":
        st.warning(f"⚠️ API status: {health.get('status')}")
except Exception as e:
    st.error(f"❌ Cannot connect to API: {e}")

# Initialize session state
if "active_run_id" not in st.session_state:
    st.session_state["active_run_id"] = None
if "polling_active" not in st.session_state:
    st.session_state["polling_active"] = False

# ========== SECTION 1: PARAMETERS ==========
st.header("1️⃣ Parameters")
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

            # Store run ID and activate polling
            st.session_state["active_run_id"] = result["id"]
            st.session_state["polling_active"] = True

            # Force immediate rerun to start polling
            st.rerun()

        except Exception as e:
            st.error(f"Failed to submit simulation: {e}")

# ========== SECTION 2: ENERGYPLUS ENGINE STATUS ==========
if st.session_state["active_run_id"]:
    st.header("2️⃣ EnergyPlus Engine")

    run_id = st.session_state["active_run_id"]

    try:
        run = client.get_run(run_id)
        status = run.get("status", "unknown")

        # Status indicator
        status_emojis = {
            "completed": "🟢",
            "running": "🔵",
            "pending": "🟡",
            "failed": "🔴",
            "cancelling": "🟠",
            "cancelled": "⚫",
        }

        # Status line with cancel button for running/pending
        col_status_label, col_cancel = st.columns([3, 1])
        with col_status_label:
            st.subheader(f"{status_emojis.get(status, '⚪')} Status: {status.upper()}")
        with col_cancel:
            if status in ["pending", "running"] and st.button(
                "🛑 Cancel", type="secondary", key="cancel_active_sim"
            ):
                try:
                    result = client.cancel_run(run_id)
                    message = result.get("message") or "Cancellation requested"
                    st.success(f"{message}")
                    st.rerun()
                except Exception as cancel_err:
                    st.error(f"Failed to cancel: {cancel_err}")

        # Show runtime and metadata
        col_status1, col_status2, col_status3 = st.columns(3)
        with col_status1:
            runtime = run.get("runtime_seconds", 0)
            st.metric("Runtime", f"{runtime:.1f}s" if runtime else "0s")
        with col_status2:
            created = run.get("created_at", "N/A")
            st.metric("Created", created[:19] if created != "N/A" else "N/A")
        with col_status3:
            user = run.get("user", "anonymous")
            st.metric("User", user)

        # Show parameters in expander
        with st.expander("📋 View Simulation Parameters"):
            st.json(run.get("params", {}))

        # Auto-polling logic with progress bar
        if status in ["pending", "running"]:
            st.info(f"Simulation {status}... Polling for updates")
            progress = poll_simulation_progress(run_id, client, poll_interval=0.5)

            # Rerun to show updated status
            st.rerun()

        elif status == "cancelling":
            st.warning("🟠 Cancellation in progress... Task will terminate at next checkpoint")
            st.info("The worker is terminating gracefully. This may take a moment.")
            # Continue polling to see when it reaches "cancelled"
            st.rerun()

        elif status == "cancelled":
            st.warning(
                f"⚫ Simulation was cancelled: {run.get('error_message', 'Cancelled by user')}"
            )
            st.session_state["polling_active"] = False

        elif status == "failed":
            st.error(f"❌ Simulation failed: {run.get('error_message', 'Unknown error')}")
            st.session_state["polling_active"] = False

        elif status == "completed":
            st.success("✅ Simulation completed successfully!")
            st.session_state["polling_active"] = False

            # ========== SECTION 3: RESULTS ==========
            st.header("3️⃣ Results")
            render_results(run, client, run_id)

    except Exception as e:
        st.error(f"Failed to load run status: {e}")
        st.session_state["polling_active"] = False
