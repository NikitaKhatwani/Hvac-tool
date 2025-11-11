"""Results visualization page."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from ui.client import get_client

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
    st.info("👆 Enter a run ID above or submit a simulation from the Design Space page.")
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

    # Display metrics
    metrics = run.get("metrics", {})
    if metrics:
        st.subheader("🎯 Overall Metrics")
        cols = st.columns(3)
        with cols[0]:
            st.metric(
                "Total EUI",
                f"{metrics.get('total_eui_kwh_m2_yr', 0):.1f} kWh/m²/yr",
            )
        with cols[1]:
            st.metric(
                "Total Site Energy",
                f"{metrics.get('total_site_energy_kwh_yr', 0):.0f} kWh/yr",
            )
        with cols[2]:
            st.metric(
                "Floor Area",
                f"{metrics.get('floor_area_m2', 0):.0f} m²",
            )

    # Fetch and display zone results
    with st.spinner("Loading zone results..."):
        zones = client.get_zone_results(run_id)

    if zones:
        st.subheader("🏢 Zone Performance")

        # Create zone comparison dataframe
        zone_df = pd.DataFrame(
            [
                {
                    "Zone": z.get("zone_name", "Unknown"),
                    "Type": z.get("zone_type", "unknown"),
                    "Peak Heating (kW)": z.get("peak_heat_w", 0) / 1000,
                    "Peak Cooling (kW)": z.get("peak_cool_w", 0) / 1000,
                    "EUI (kWh/m²/yr)": z.get("eui_kwh_per_m2_per_year", 0),
                }
                for z in zones
            ]
        )

        # Display table
        st.dataframe(zone_df, width="stretch")

        # Peak loads chart
        st.subheader("Peak Loads Comparison")
        fig_peaks = go.Figure()
        fig_peaks.add_trace(
            go.Bar(
                name="Peak Heating",
                x=zone_df["Zone"],
                y=zone_df["Peak Heating (kW)"],
                marker_color="indianred",
            )
        )
        fig_peaks.add_trace(
            go.Bar(
                name="Peak Cooling",
                x=zone_df["Zone"],
                y=zone_df["Peak Cooling (kW)"],
                marker_color="lightblue",
            )
        )
        fig_peaks.update_layout(
            barmode="group",
            yaxis_title="Peak Load (kW)",
            xaxis_title="Zone",
        )
        st.plotly_chart(fig_peaks, use_container_width=True)

        # EUI chart
        st.subheader("Energy Use Intensity by Zone")
        fig_eui = px.bar(
            zone_df,
            x="Zone",
            y="EUI (kWh/m²/yr)",
            color="Type",
            title="EUI by Zone Type",
        )
        st.plotly_chart(fig_eui, use_container_width=True)

        # Demand bins (if available)
        if zones and "demand_bins" in zones[0]:
            st.subheader("Demand Distribution (Core vs Perimeter)")
            core_zones = [z for z in zones if z.get("zone_type") == "core"]
            perimeter_zones = [z for z in zones if z.get("zone_type") == "perimeter"]

            if core_zones and perimeter_zones:
                col_a, col_b = st.columns(2)

                with col_a:
                    st.write("**Core Zone Demand Bins**")
                    core_bins = core_zones[0].get("demand_bins", {})
                    if core_bins:
                        st.bar_chart(core_bins)

                with col_b:
                    st.write("**Perimeter Zone Demand Bins**")
                    perimeter_bins = perimeter_zones[0].get("demand_bins", {})
                    if perimeter_bins:
                        st.bar_chart(perimeter_bins)

    # Artifacts section
    st.subheader("📦 Artifacts")
    try:
        artifacts = client.list_artifacts(run_id)
        artifact_cache = st.session_state.setdefault("artifact_cache", {})
        if artifacts:
            for artifact in artifacts:
                col_a, col_b, col_c = st.columns([3, 1, 1])
                with col_a:
                    st.text(f"📄 {artifact['filename']}")
                with col_b:
                    st.text(f"{artifact['size_bytes'] / 1024:.1f} KB")
                with col_c:
                    data = artifact_cache.get(artifact["id"])
                    if data is None:
                        try:
                            data = client.download_artifact_bytes(artifact["id"])
                            artifact_cache[artifact["id"]] = data
                        except Exception as download_err:
                            st.error(f"Download failed: {download_err}")
                            continue
                    st.download_button(
                        "⬇️ Download",
                        data=data,
                        file_name=artifact["filename"],
                        mime="application/octet-stream",
                        key=f"artifact-download-{artifact['id']}",
                    )
        else:
            st.info("No artifacts available")
    except Exception as e:
        st.warning(f"Could not load artifacts: {e}")

except Exception as e:
    st.error(f"Failed to load run: {e}")
