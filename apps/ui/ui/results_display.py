"""Shared results display components for Streamlit UI."""

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from core.config import get_settings
from ui.client import APIClient

settings = get_settings()


def render_results(
    run: dict[str, Any],
    client: APIClient,
    run_id: str,
    *,
    show_artifacts: bool = True,
    show_timeseries: bool = True,
) -> None:
    """
    Render simulation results for a completed run.

    Args:
        run: Run data from API
        client: API client instance
        run_id: Run ID string
        show_artifacts: Whether to show artifacts section
        show_timeseries: Whether to show timeseries charts
    """
    # RunPeriod selector
    metrics = run.get("metrics", {})
    selected_period = None

    if isinstance(metrics, dict) and metrics:
        run_periods = list(metrics.keys())

        # If multiple RunPeriods, show selector
        if len(run_periods) > 1:
            st.subheader("🗓️ Run Period Selection")
            selected_period = st.selectbox(
                "Select Run Period",
                options=run_periods,
                help="Select which simulation period to view",
                key=f"period_select_{run_id}",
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
                    f"{period_metrics.get('total_eui_kwh_m2_yr', 0):.1f} kWh/m²/yr",
                    help="Energy Use Intensity (kWh/m²/yr)",
                )
            with col_m2:
                st.metric(
                    "Total Site Energy",
                    f"{period_metrics.get('total_site_energy_kwh_yr', 0):,.0f} kWh/yr",
                    help="Annual site energy consumption (kWh/yr)",
                )
            with col_m3:
                st.metric(
                    "Floor Area",
                    f"{period_metrics.get('floor_area_m2', 0):,.0f} m²",
                    help="Total building floor area (m²)",
                )

    st.divider()

    # Zone performance
    try:
        all_zones = client.get_zone_results(run_id)

        # If selected_period is None, try to infer it from zone results
        if selected_period is None and all_zones:
            selected_period = all_zones[0].get("run_period_name")

        # Filter zones by selected RunPeriod
        if selected_period:
            zones = [z for z in all_zones if z.get("run_period_name") == selected_period]
        else:
            zones = all_zones

        if zones:
            period_label = selected_period or "All Periods"
            st.subheader(f"🏢 Zone Performance ({period_label})")

            # Create zone dataframe with both peak types
            zone_df = pd.DataFrame(
                [
                    {
                        "Run Period": z.get("run_period_name", "Unknown"),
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

            st.dataframe(zone_df, use_container_width=True)

            # Peak loads chart - Design vs Coincident
            col_chart1, col_chart2 = st.columns(2)

            with col_chart1:
                st.write("**Peak Loads: Design vs Coincident**")
                st.caption("Design = Equipment sizing | Coincident = Actual concurrent")
                fig_peaks = go.Figure()
                fig_peaks.add_trace(
                    go.Bar(
                        name="Design Heat",
                        x=zone_df["Zone"],
                        y=zone_df["Design Peak Heat (kW)"],
                        marker_color="darkred",
                    )
                )
                fig_peaks.add_trace(
                    go.Bar(
                        name="Coincident Heat",
                        x=zone_df["Zone"],
                        y=zone_df["Coincident Peak Heat (kW)"],
                        marker_color="indianred",
                    )
                )
                fig_peaks.add_trace(
                    go.Bar(
                        name="Design Cool",
                        x=zone_df["Zone"],
                        y=zone_df["Design Peak Cool (kW)"],
                        marker_color="darkblue",
                    )
                )
                fig_peaks.add_trace(
                    go.Bar(
                        name="Coincident Cool",
                        x=zone_df["Zone"],
                        y=zone_df["Coincident Peak Cool (kW)"],
                        marker_color="lightblue",
                    )
                )
                fig_peaks.update_layout(
                    barmode="group",
                    yaxis_title="Peak Load (kW)",
                    xaxis_title="Zone",
                    height=350,
                    showlegend=True,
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
            _render_temperature_bins(building_zone)

    except Exception as e:
        st.warning(f"Could not load zone results: {e}")

    # Timeseries charts
    if show_timeseries:
        st.divider()
        _render_timeseries(client, run_id, selected_period)

    # Artifacts section
    if show_artifacts:
        st.divider()
        _render_artifacts(client, run_id)


def _render_temperature_bins(building_zone: dict[str, Any] | None) -> None:
    """Render temperature bins visualization."""
    st.subheader("🌡️ Energy by Outdoor Temperature")

    if not building_zone or not building_zone.get("demand_bins"):
        st.info("Temperature bin data not available")
        return

    demand_bins = building_zone["demand_bins"]

    # Create tabs for Fahrenheit and Celsius
    tab_f, tab_c = st.tabs(["Fahrenheit", "Celsius"])

    with tab_f:
        fahrenheit_bins = demand_bins.get("fahrenheit", {})
        if fahrenheit_bins:
            f_data = [
                {
                    "Temperature Range": bin_key.replace("_to_", " to "),
                    "Heating (kWh)": values.get("heating_kwh", 0),
                    "Cooling (kWh)": values.get("cooling_kwh", 0),
                }
                for bin_key, values in fahrenheit_bins.items()
            ]
            f_df = pd.DataFrame(f_data)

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
            c_data = [
                {
                    "Temperature Range": bin_key.replace("_to_", " to "),
                    "Heating (kWh)": values.get("heating_kwh", 0),
                    "Cooling (kWh)": values.get("cooling_kwh", 0),
                }
                for bin_key, values in celsius_bins.items()
            ]
            c_df = pd.DataFrame(c_data)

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


def _render_timeseries(client: APIClient, run_id: str, selected_period: str | None) -> None:
    """Render timeseries charts."""
    period_label = selected_period or "All Periods"
    st.subheader(f"📈 Timeseries Analysis ({period_label})")

    try:
        with st.spinner("Loading timeseries data..."):
            timeseries = client.get_timeseries(run_id, run_period_name=selected_period or None)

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


def _render_artifacts(client: APIClient, run_id: str) -> None:
    """Render artifacts section."""
    st.subheader("📦 Available Artifacts")

    try:
        artifacts = client.list_artifacts(run_id)
        artifact_cache = st.session_state.setdefault("artifact_cache", {})

        # Apply simplified mode: only show IDF artifacts
        if settings.ui_simplified_mode:
            artifacts = [a for a in artifacts if a["kind"] == "idf"]

        if artifacts:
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
                            key=f"download-{run_id}-{artifact['id']}",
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
