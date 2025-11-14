"""Unified simulation page showing the complete workflow on a single page."""

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from ui.client import get_client
from ui.progress import poll_simulation_progress

"""Render the unified simulation page with Parameters → Engine → Results → Export."""
st.title("🔬 EnergyPlus Simulation Platform")
st.markdown("Complete workflow from parameter selection to results visualization")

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

        if weather_available and weather_files:
            weather_options = {}
            for wf in weather_files:
                display_name = f"{wf['city']}, {wf['country']} ({wf['climate_zone']})"
                weather_options[wf["id"]] = display_name

            selected_weather = st.selectbox(
                "Weather File",
                options=list(weather_options.keys()),
                format_func=lambda x: weather_options[x],  # pyright: ignore[reportUnknownLambdaType]
                help="Select a weather file for the simulation",
            )
        else:
            st.warning(
                "⚠️ Weather service not available or no weather files found. "
                "Make sure weather files are seeded."
            )
            selected_weather = None

    with col_weather2:
        st.markdown("**Climate Zone**")
        st.info("5A")

    st.divider()

    st.subheader("Building Geometry")
    col1, col2 = st.columns(2)

    with col1:
        floor_area_m2 = st.slider(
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

    with col2:
        aspect_ratio = st.slider(
            "Aspect Ratio (Length/Width)",
            min_value=1.0,
            max_value=4.0,
            value=1.5,
            step=0.1,
        )

        orientation_deg = st.slider(
            "Orientation (degrees)",
            min_value=0.0,
            max_value=360.0,
            value=0.0,
            step=15.0,
        )

    st.divider()

    st.subheader("Building Envelope")
    col3, col4 = st.columns(2)

    with col3:
        wall_u_value_w_per_m2_k = st.slider(
            "Wall U-Value (W/m²K)",
            min_value=0.1,
            max_value=2.0,
            value=0.5,
            step=0.1,
        )

        roof_u_value_w_per_m2_k = st.slider(
            "Roof U-Value (W/m²K)",
            min_value=0.1,
            max_value=2.0,
            value=0.3,
            step=0.1,
        )

    with col4:
        window_u_value_w_per_m2_k = st.slider(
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

    st.divider()

    st.subheader("HVAC Systems")
    col5, col6 = st.columns(2)

    with col5:
        hvac_cop = st.slider(
            "HVAC COP",
            min_value=2.0,
            max_value=5.0,
            value=3.0,
            step=0.1,
        )

    with col6:
        ventilation_rate_m3_per_s_per_person = st.slider(
            "Ventilation Rate (m³/s/person)",
            min_value=0.001,
            max_value=0.02,
            value=0.01,
            step=0.001,
        )

    # Submit button
    submitted = st.form_submit_button("▶️ Run Simulation", type="primary")

    if submitted:
        if not selected_weather:
            st.error("No weather file selected. Please ensure weather files are available.")
            st.stop()

        # Build params dictionary
        params = {
            "floor_area_m2": floor_area_m2,
            "window_to_wall_ratio": window_to_wall_ratio,
            "aspect_ratio": aspect_ratio,
            "orientation_deg": orientation_deg,
            "wall_u_value_w_per_m2_k": wall_u_value_w_per_m2_k,
            "roof_u_value_w_per_m2_k": roof_u_value_w_per_m2_k,
            "window_u_value_w_per_m2_k": window_u_value_w_per_m2_k,
            "window_shgc": window_shgc,
            "hvac_cop": hvac_cop,
            "ventilation_rate_m3_per_s_per_person": ventilation_rate_m3_per_s_per_person,
            "climate_zone": "5A",
            "building_type": "office",
            "weather_file_id": selected_weather,
        }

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

        st.subheader(f"{status_emojis.get(status, '⚪')} Status: {status.upper()}")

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

        # Cancel button for pending/running simulations
        if status in ["pending", "running"] and st.button(
            "🛑 Cancel Simulation", type="secondary", key="cancel_active_sim"
        ):
            try:
                result = client.cancel_run(run_id)
                message = result.get("message") or "Cancellation requested successfully"
                st.success(f"Cancellation requested: {message}")
                st.rerun()
            except Exception as cancel_err:
                st.error(f"Failed to cancel simulation: {cancel_err}")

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
                    st.subheader(f"📊 Key Metrics ({selected_period})")
                    col_m1, col_m2, col_m3 = st.columns(3)
                    with col_m1:
                        st.metric(
                            "Total EUI",
                            f"{period_metrics.get('total_eui_kwh_m2_yr', 0):.1f}",
                            delta=None,
                            help="Energy Use Intensity (kWh/m²/yr)",
                        )
                    with col_m2:
                        st.metric(
                            "Total Site Energy",
                            f"{period_metrics.get('total_site_energy_kwh_yr', 0):,.0f}",
                            delta=None,
                            help="Annual site energy consumption (kWh/yr)",
                        )
                    with col_m3:
                        st.metric(
                            "Floor Area",
                            f"{period_metrics.get('floor_area_m2', 0):,.0f}",
                            delta=None,
                            help="Total building floor area (m²)",
                        )
            else:
                selected_period = "Annual"  # Default fallback

            st.divider()

            # Zone performance
            try:
                all_zones = client.get_zone_results(run_id)

                # Filter zones by selected RunPeriod
                zones = [z for z in all_zones if z.get("run_period_name") == selected_period]

                if zones:
                    st.subheader(f"🏢 Zone Performance ({selected_period})")

                    # Create zone dataframe
                    zone_df = pd.DataFrame(
                        [
                            {
                                "Run Period": z.get("run_period_name", "Annual"),
                                "Zone": z.get("zone_name", "Unknown"),
                                "Type": z.get("zone_type", "unknown"),
                                "Peak Heating (kW)": z.get("peak_heat_w", 0) / 1000,
                                "Peak Cooling (kW)": z.get("peak_cool_w", 0) / 1000,
                                "EUI (kWh/m²/yr)": z.get("eui_kwh_per_m2_per_year", 0),
                            }
                            for z in zones
                        ]
                    )

                    st.dataframe(zone_df, width="stretch")

                    # Peak loads chart
                    col_chart1, col_chart2 = st.columns(2)

                    with col_chart1:
                        st.write("**Peak Loads Comparison**")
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
                            height=350,
                        )
                        st.plotly_chart(fig_peaks, use_container_width=True)

                    with col_chart2:
                        st.write("**Energy Use Intensity by Zone**")
                        fig_eui = px.bar(
                            zone_df,
                            x="Zone",
                            y="EUI (kWh/m²/yr)",
                            color="Type",
                            height=350,
                        )
                        st.plotly_chart(fig_eui, use_container_width=True)

                    # Monthly EFLH visualization
                    st.subheader("📅 Monthly Equivalent Full-Load Hours (EFLH)")

                    # Get whole-building data
                    building_zone = next(
                        (z for z in zones if z.get("zone_type") == "building"), None
                    )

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
                            yaxis_title="Equivalent Full-Load Hours",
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

            except Exception as e:
                st.warning(f"Could not load zone results: {e}")

            st.divider()

            # Timeseries charts
            st.subheader(f"📈 Timeseries Analysis ({selected_period})")

            try:
                with st.spinner("Loading timeseries data..."):
                    timeseries = client.get_timeseries(run_id, run_period_name=selected_period)

                if timeseries and timeseries.get("timestamps"):
                    # Energy consumption chart
                    st.write("**Hourly Energy Consumption**")
                    energy_df = pd.DataFrame(
                        {
                            "Timestamp": timeseries.get("timestamps", []),
                            "Energy (kWh)": timeseries.get("energy_consumption", []),
                        }
                    )
                    fig_energy = px.line(
                        energy_df,
                        x="Timestamp",
                        y="Energy (kWh)",
                        title="Hourly Energy Consumption",
                    )
                    fig_energy.update_xaxes(tickangle=45)
                    st.plotly_chart(fig_energy, use_container_width=True)

                    # Zone temperatures
                    zone_temps = timeseries.get("zone_temperatures", {})
                    if zone_temps:
                        st.write("**Zone Temperatures Over Time**")
                        temp_data: dict[str, Any] = {"Timestamp": timeseries["timestamps"]}
                        for zone_name, temps in zone_temps.items():
                            temp_data[zone_name] = temps

                        temp_df = pd.DataFrame(temp_data)
                        fig_temp = px.line(
                            temp_df,
                            x="Timestamp",
                            y=[col for col in temp_df.columns if col != "Timestamp"],
                            title="Zone Air Temperatures",
                            labels={"value": "Temperature (°C)", "variable": "Zone"},
                        )
                        fig_temp.update_xaxes(tickangle=45)
                        st.plotly_chart(fig_temp, use_container_width=True)

                    # Heating and cooling loads
                    heating_loads = timeseries.get("heating_loads", {})
                    cooling_loads = timeseries.get("cooling_loads", {})

                    if heating_loads or cooling_loads:
                        col_load1, col_load2 = st.columns(2)

                        with col_load1:
                            if heating_loads:
                                st.write("**Heating Loads Over Time**")
                                heat_data: dict[str, Any] = {"Timestamp": timeseries["timestamps"]}
                                for zone_name, loads in heating_loads.items():
                                    heat_data[zone_name] = loads

                                heat_df = pd.DataFrame(heat_data)
                                fig_heat = px.line(
                                    heat_df,
                                    x="Timestamp",
                                    y=[col for col in heat_df.columns if col != "Timestamp"],
                                    title="Heating Loads by Zone",
                                    labels={"value": "Load (W)", "variable": "Zone"},
                                )
                                fig_heat.update_xaxes(tickangle=45)
                                st.plotly_chart(fig_heat, use_container_width=True)

                        with col_load2:
                            if cooling_loads:
                                st.write("**Cooling Loads Over Time**")
                                cool_data: dict[str, Any] = {"Timestamp": timeseries["timestamps"]}
                                for zone_name, loads in cooling_loads.items():
                                    cool_data[zone_name] = loads

                                cool_df = pd.DataFrame(cool_data)
                                fig_cool = px.line(
                                    cool_df,
                                    x="Timestamp",
                                    y=[col for col in cool_df.columns if col != "Timestamp"],
                                    title="Cooling Loads by Zone",
                                    labels={"value": "Load (W)", "variable": "Zone"},
                                )
                                fig_cool.update_xaxes(tickangle=45)
                                st.plotly_chart(fig_cool, use_container_width=True)

                else:
                    st.info(
                        "ℹ️ No timeseries data available. "
                        "This may occur with mock simulations or if SQL output is unavailable."
                    )

            except Exception as e:
                st.warning(f"Could not load timeseries data: {e}")

            st.divider()

            # ========== SECTION 4: IDF EXPORT ==========
            st.header("4️⃣ IDF Export")

            try:
                artifacts = client.list_artifacts(run_id)
                artifact_cache = st.session_state.setdefault("artifact_cache", {})
                if artifacts:
                    st.subheader("📦 Available Artifacts")

                    for artifact in artifacts:
                        col_a, col_b, col_c, col_d = st.columns([3, 1, 1, 1])
                        with col_a:
                            icon = "📄" if artifact["kind"] == "idf" else "📊"
                            st.text(f"{icon} {artifact['filename']}")
                        with col_b:
                            st.text(artifact["kind"].upper())
                        with col_c:
                            st.text(f"{artifact['size_bytes'] / 1024:.1f} KB")
                        with col_d:
                            data = artifact_cache.get(artifact["id"])
                            if data is None:
                                try:
                                    data = client.download_artifact_bytes(artifact["id"])
                                    artifact_cache[artifact["id"]] = data
                                except Exception as download_err:
                                    st.error(f"Download failed: {download_err}")
                                    data = None
                            if data:
                                st.download_button(
                                    "⬇️ Download",
                                    data=data,
                                    file_name=artifact["filename"],
                                    mime="application/octet-stream",
                                    key=f"unified-download-{artifact['id']}",
                                )

                    idf_artifacts = [a for a in artifacts if a["kind"] == "idf"]
                    if idf_artifacts:
                        st.success(
                            f"✅ IDF file available: {idf_artifacts[0]['filename']} "
                            f"({idf_artifacts[0]['size_bytes'] / 1024:.1f} KB)"
                        )

                else:
                    st.info("No artifacts available yet")

            except Exception as e:
                st.warning(f"Could not load artifacts: {e}")

    except Exception as e:
        st.error(f"Failed to load run status: {e}")
        st.session_state["polling_active"] = False
