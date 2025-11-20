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

    # RunPeriod selector
    metrics = run.get("metrics", {})
    if isinstance(metrics, dict) and metrics:
        run_periods = list(metrics.keys())

        # If multiple RunPeriods, show selector
        if len(run_periods) > 1:
            st.subheader("🗓️ Run Period Selection")
            selected_period = st.selectbox(
                "Select Run Period",
                options=run_periods,
                help="Select which simulation period to view",
            )
        else:
            selected_period = run_periods[0]

        # Display metrics for selected RunPeriod
        period_metrics = metrics.get(selected_period, {})
        if period_metrics:
            st.subheader(f"🎯 Overall Metrics ({selected_period})")
            cols = st.columns(3)
            with cols[0]:
                st.metric(
                    "Total EUI",
                    f"{period_metrics.get('total_eui_kwh_m2_yr', 0):.1f} kWh/m²/yr",
                )
            with cols[1]:
                st.metric(
                    "Total Site Energy",
                    f"{period_metrics.get('total_site_energy_kwh_yr', 0):.0f} kWh/yr",
                )
            with cols[2]:
                st.metric(
                    "Floor Area",
                    f"{period_metrics.get('floor_area_m2', 0):.0f} m²",
                )
    else:
        selected_period = "Annual"  # Default fallback

    # Fetch and display zone results
    with st.spinner("Loading zone results..."):
        all_zones = client.get_zone_results(run_id)

    # Filter zones by selected RunPeriod
    zones = [z for z in all_zones if z.get("run_period_name") == selected_period]

    if zones:
        st.subheader(f"🏢 Zone Performance ({selected_period})")

        # Create zone comparison dataframe with both peak types
        zone_df = pd.DataFrame(
            [
                {
                    "Run Period": z.get("run_period_name", "Annual"),
                    "Zone": z.get("zone_name", "Unknown"),
                    "Type": z.get("zone_type", "unknown"),
                    "Design Peak Heat (kW)": z.get("design_peak_heat_w", 0) / 1000,
                    "Coincident Peak Heat (kW)": z.get("coincident_peak_heat_w", 0) / 1000,
                    "Design Peak Cool (kW)": z.get("design_peak_cool_w", 0) / 1000,
                    "Coincident Peak Cool (kW)": z.get("coincident_peak_cool_w", 0) / 1000,
                    "EUI (kWh/m²/yr)": z.get("eui_kwh_per_m2_per_year", 0),
                }
                for z in zones
            ]
        )

        # Display table
        st.dataframe(zone_df, width="stretch")

        # Peak loads chart - Design vs Coincident
        st.subheader("Peak Loads Comparison: Design vs Coincident")
        st.info(
            "**Design Peak**: Sum of individual zone peaks (for equipment sizing). "
            "**Coincident Peak**: Actual concurrent peak (lower due to diversity)."
        )

        fig_peaks = go.Figure()
        # Design peaks
        fig_peaks.add_trace(
            go.Bar(
                name="Design Heat",
                x=zone_df["Zone"],
                y=zone_df["Design Peak Heat (kW)"],
                marker_color="darkred",
                legendgroup="heating",
            )
        )
        fig_peaks.add_trace(
            go.Bar(
                name="Coincident Heat",
                x=zone_df["Zone"],
                y=zone_df["Coincident Peak Heat (kW)"],
                marker_color="indianred",
                legendgroup="heating",
            )
        )
        fig_peaks.add_trace(
            go.Bar(
                name="Design Cool",
                x=zone_df["Zone"],
                y=zone_df["Design Peak Cool (kW)"],
                marker_color="darkblue",
                legendgroup="cooling",
            )
        )
        fig_peaks.add_trace(
            go.Bar(
                name="Coincident Cool",
                x=zone_df["Zone"],
                y=zone_df["Coincident Peak Cool (kW)"],
                marker_color="lightblue",
                legendgroup="cooling",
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

        # Monthly EFLH visualization
        st.subheader("📅 Monthly Equivalent Full-Load Hours (EFLH)")

        # Get whole-building data
        building_zone = next((z for z in zones if z.get("zone_type") == "building"), None)

        if building_zone and building_zone.get("monthly_eflh"):
            monthly_eflh = building_zone["monthly_eflh"]

            # Create dataframe for monthly EFLH
            eflh_data = []
            for month_name, values in monthly_eflh.items():
                eflh_data.append(
                    {
                        "Month": month_name.capitalize(),
                        "Heating EFLH": values.get("heating_eflh", 0),
                        "Cooling EFLH": values.get("cooling_eflh", 0),
                    }
                )

            eflh_df = pd.DataFrame(eflh_data)

            # Create grouped bar chart
            fig_eflh = go.Figure()
            fig_eflh.add_trace(
                go.Bar(
                    name="Heating EFLH",
                    x=eflh_df["Month"],
                    y=eflh_df["Heating EFLH"],
                    marker_color="indianred",
                )
            )
            fig_eflh.add_trace(
                go.Bar(
                    name="Cooling EFLH",
                    x=eflh_df["Month"],
                    y=eflh_df["Cooling EFLH"],
                    marker_color="lightblue",
                )
            )
            fig_eflh.update_layout(
                barmode="group",
                yaxis_title="Equivalent Full-Load Hours (hrs)",
                xaxis_title="Month",
                height=400,
            )
            st.plotly_chart(fig_eflh, use_container_width=True)
        else:
            st.info("Monthly EFLH data not available")

        # Temperature bins visualization
        st.subheader("🌡️ Energy by Outdoor Temperature")

        if building_zone and building_zone.get("demand_bins"):
            demand_bins = building_zone["demand_bins"]

            # Create tabs for Fahrenheit and Celsius
            tab_f, tab_c = st.tabs(["Fahrenheit", "Celsius"])

            with tab_f:
                fahrenheit_bins = demand_bins.get("fahrenheit", {})
                if fahrenheit_bins:
                    # Extract data
                    f_data = []
                    for bin_key, values in fahrenheit_bins.items():
                        f_data.append(
                            {
                                "Temperature Range": bin_key.replace("_to_", " to "),
                                "Heating (kWh)": values.get("heating_kwh", 0),
                                "Cooling (kWh)": values.get("cooling_kwh", 0),
                            }
                        )

                    f_df = pd.DataFrame(f_data)

                    # Create stacked bar chart
                    fig_f = go.Figure()
                    fig_f.add_trace(
                        go.Bar(
                            name="Heating",
                            x=f_df["Temperature Range"],
                            y=f_df["Heating (kWh)"],
                            marker_color="indianred",
                        )
                    )
                    fig_f.add_trace(
                        go.Bar(
                            name="Cooling",
                            x=f_df["Temperature Range"],
                            y=f_df["Cooling (kWh)"],
                            marker_color="lightblue",
                        )
                    )
                    fig_f.update_layout(
                        barmode="stack",
                        yaxis_title="Energy (kWh)",
                        xaxis_title="Outdoor Temperature Range",
                        height=500,
                    )
                    st.plotly_chart(fig_f, use_container_width=True)
                else:
                    st.info("Fahrenheit bin data not available")

            with tab_c:
                celsius_bins = demand_bins.get("celsius", {})
                if celsius_bins:
                    # Extract data
                    c_data = []
                    for bin_key, values in celsius_bins.items():
                        c_data.append(
                            {
                                "Temperature Range": bin_key.replace("_to_", " to "),
                                "Heating (kWh)": values.get("heating_kwh", 0),
                                "Cooling (kWh)": values.get("cooling_kwh", 0),
                            }
                        )

                    c_df = pd.DataFrame(c_data)

                    # Create stacked bar chart
                    fig_c = go.Figure()
                    fig_c.add_trace(
                        go.Bar(
                            name="Heating",
                            x=c_df["Temperature Range"],
                            y=c_df["Heating (kWh)"],
                            marker_color="indianred",
                        )
                    )
                    fig_c.add_trace(
                        go.Bar(
                            name="Cooling",
                            x=c_df["Temperature Range"],
                            y=c_df["Cooling (kWh)"],
                            marker_color="lightblue",
                        )
                    )
                    fig_c.update_layout(
                        barmode="stack",
                        yaxis_title="Energy (kWh)",
                        xaxis_title="Outdoor Temperature Range",
                        height=500,
                    )
                    st.plotly_chart(fig_c, use_container_width=True)
                else:
                    st.info("Celsius bin data not available")
        else:
            st.info("Temperature bin data not available")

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
