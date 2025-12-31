"""Shared results display components for Streamlit UI."""

import math
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from core.config import get_settings
from ui.client import APIClient

settings = get_settings()


# =============================================================================
# Cached API calls - reduce network round-trips on page reruns
# =============================================================================


@st.cache_data(ttl=60, show_spinner=False)
def _cached_get_zone_results(_base_url: str, run_id: str) -> list[dict[str, Any]]:
    """Cached zone results fetch. TTL=60s for completed runs."""
    from ui.client import APIClient

    client = APIClient(base_url=_base_url)
    return client.get_zone_results(run_id)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_get_timeseries(
    _base_url: str, run_id: str, run_period_name: str | None
) -> dict[str, Any]:
    """Cached timeseries fetch. TTL=60s - this is the largest payload."""
    from ui.client import APIClient

    client = APIClient(base_url=_base_url)
    return client.get_timeseries(run_id, run_period_name)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_list_artifacts(_base_url: str, run_id: str) -> list[dict[str, Any]]:
    """Cached artifacts list. TTL=60s for completed runs."""
    from ui.client import APIClient

    client = APIClient(base_url=_base_url)
    return client.list_artifacts(run_id)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_get_peak_load_components(_base_url: str, run_id: str) -> dict[str, Any]:
    """Cached peak load components. TTL=60s for completed runs."""
    from ui.client import APIClient

    client = APIClient(base_url=_base_url)
    return client.get_peak_load_components(run_id)


@st.cache_data(ttl=300, show_spinner=False)
def _cached_get_weather_file(_base_url: str, weather_id: str) -> dict[str, Any] | None:
    """Cached weather file metadata. TTL=5min - rarely changes."""
    from ui.client import APIClient

    client = APIClient(base_url=_base_url)
    try:
        return client.get_weather_file(weather_id)
    except Exception:
        return None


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
        all_zones = _cached_get_zone_results(client.base_url, run_id)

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
            st.caption(
                "Zone types: **Core** = interior (no exterior walls) · "
                "**Perimeter** = edge zones · **Building** = whole-building total"
            )

            # Create zone dataframe with both peak types
            # Note: For "building" (whole-building) zone, design peaks are hidden since
            # summing individual zone design peaks has no physical meaning - only
            # coincident peaks represent the actual whole-building peak demand.
            zone_df = pd.DataFrame(
                [
                    {
                        "Run Period": z.get("run_period_name", "Unknown"),
                        "Zone": z.get("zone_name", "Unknown"),
                        "Type": z.get("zone_type", "unknown"),
                        # Hide design peaks for building zone (sum has no physical meaning)
                        # Using NaN displays as empty cell in Streamlit
                        "Design Peak Heat (kW)": (
                            math.nan
                            if z.get("zone_type") == "building"
                            else z.get("design_peak_heat_w", 0) / 1000
                        ),
                        "Coincident Peak Heat (kW)": z.get("coincident_peak_heat_w", 0) / 1000,
                        "Design Peak Cool (kW)": (
                            math.nan
                            if z.get("zone_type") == "building"
                            else z.get("design_peak_cool_w", 0) / 1000
                        ),
                        "Coincident Peak Cool (kW)": z.get("coincident_peak_cool_w", 0) / 1000,
                    }
                    for z in zones
                ]
            )

            # Format numeric columns and replace NaN with "-"
            # Drop coincident columns and building row from display (chart still uses zone_df)
            display_df = zone_df.drop(
                columns=["Coincident Peak Heat (kW)", "Coincident Peak Cool (kW)"]
            ).copy()
            display_df = display_df[display_df["Type"] != "building"]
            display_df = display_df.sort_values(["Type", "Zone"])
            numeric_cols = [
                "Design Peak Heat (kW)",
                "Design Peak Cool (kW)",
            ]

            def format_value(x: float) -> str:
                return "-" if pd.isna(x) else f"{x:.2f}"

            for col in numeric_cols:
                display_df[col] = display_df[col].apply(format_value)
            st.dataframe(display_df, use_container_width=True)

            # Peak loads chart - Design vs Coincident (simplified mode shows only design)
            if settings.ui_simplified_mode:
                st.write("**Peak Loads**")
            else:
                st.write("**Peak Loads: Design vs Coincident**")
                st.caption("Design = Equipment sizing | Coincident = Actual concurrent")
            fig_peaks = go.Figure()
            fig_peaks.add_trace(
                go.Bar(
                    name="Design Heat" if not settings.ui_simplified_mode else "Heating",
                    x=zone_df["Zone"],
                    y=zone_df["Design Peak Heat (kW)"],
                    marker_color="darkred",
                )
            )
            if not settings.ui_simplified_mode:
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
                    name="Design Cool" if not settings.ui_simplified_mode else "Cooling",
                    x=zone_df["Zone"],
                    y=zone_df["Design Peak Cool (kW)"],
                    marker_color="darkblue",
                )
            )
            if not settings.ui_simplified_mode:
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

            # Peak Load Breakdown visualization (hidden in simplified mode)
            if not settings.ui_simplified_mode:
                _render_peak_load_breakdown(client, run_id)

            # Monthly EFLH visualization
            st.subheader("📅 Monthly Equivalent Full-Load Hours (EFLH)")
            st.caption(
                "EFLH = hours at peak load to match monthly energy. "
                "Higher values indicate more heating/cooling demand."
            )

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

            # Calculator export
            _render_calculator_export(client, run_id, selected_period, run)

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
    st.caption(
        "Energy consumption grouped by outdoor temperature ranges. "
        "Shows heating/cooling thresholds and climate sensitivity."
    )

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


def _create_polar_heatmap_figure(
    data: list[float],
    load_type: str,
    start_month: int = 0,
    end_month: int = 11,
) -> go.Figure | None:
    """Create a polar heatmap figure for the given load data at hourly resolution.

    Args:
        data: List of 8760 hourly load values
        load_type: "cooling" or "heating"
        start_month: Start month index (0=Jan, 11=Dec)
        end_month: End month index (0=Jan, 11=Dec)
    """
    import numpy as np

    if not data or len(data) < 8760:
        return None

    # Convert to numpy array and reshape to (365, 24) - days x hours
    data_array = np.array(data[:8760]) / 1000  # Convert to kW
    daily_data = data_array.reshape(365, 24)

    # Month labels and days
    month_names = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]
    days_per_month = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

    # Calculate day-of-year for each month start
    month_start_days = [0]
    for days in days_per_month[:-1]:
        month_start_days.append(month_start_days[-1] + days)

    # Filter to selected month range
    start_day = month_start_days[start_month]
    end_day = month_start_days[end_month] + days_per_month[end_month]

    filtered_data = daily_data[start_day:end_day, :]
    num_days = end_day - start_day

    # Build filtered month info for ticks and hover
    filtered_months = list(range(start_month, end_month + 1))
    filtered_month_names = [month_names[m] for m in filtered_months]

    # Calculate tick positions for filtered view
    filtered_month_start_days = []
    cumulative_day = 0
    for m in filtered_months:
        filtered_month_start_days.append(cumulative_day)
        cumulative_day += days_per_month[m]

    fig = go.Figure()

    # Color scale - blue for cooling, orange/red for heating
    colorscale = "Blues" if load_type == "cooling" else "OrRd"
    max_val = float(np.max(filtered_data))
    min_val = float(np.min(filtered_data))

    # Create bars for each hour ring
    degrees_per_day = 360 / num_days

    for hour in range(23, -1, -1):
        values = filtered_data[:, hour]
        theta = [(d * degrees_per_day + degrees_per_day / 2) for d in range(num_days)]

        # Create customdata with date info
        customdata = []
        day_counter = 0
        for m in filtered_months:
            for day_in_month in range(1, days_per_month[m] + 1):
                if day_counter < num_days:
                    customdata.append(
                        [f"{month_names[m]} {day_in_month}", hour, values[day_counter]]
                    )
                    day_counter += 1

        fig.add_trace(
            go.Barpolar(
                r=[1] * num_days,
                theta=theta,
                width=[degrees_per_day * 0.95] * num_days,
                marker={
                    "color": values,
                    "colorscale": colorscale,
                    "cmin": min_val,
                    "cmax": max_val,
                    "line": {"width": 0},
                },
                base=[hour] * num_days,
                name=f"Hour {hour}",
                showlegend=False,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "Hour: %{customdata[1]}:00<br>"
                    "Load: %{customdata[2]:.1f} kW<extra></extra>"
                ),
                customdata=customdata,
            )
        )

    # Update layout
    title_emoji = "❄️" if load_type == "cooling" else "🔥"

    # Month tick positions for filtered view
    month_tick_vals = [d * degrees_per_day for d in filtered_month_start_days]

    fig.update_layout(
        polar={
            "radialaxis": {
                "visible": True,
                "range": [0, 24],
                "tickvals": [6, 12, 18, 24],
                "ticktext": ["6am", "12pm", "6pm", "12am"],
                "tickfont": {"size": 9, "color": "gray"},
                "showgrid": False,
                "showline": False,
            },
            "angularaxis": {
                "tickvals": month_tick_vals,
                "ticktext": filtered_month_names,
                "direction": "clockwise",
                "rotation": 90,
                "showgrid": False,
            },
            "bgcolor": "rgba(0,0,0,0)",
        },
        showlegend=False,
        height=400,
        title={
            "text": f"{title_emoji} {load_type.title()}",
            "x": 0.5,
            "font": {"size": 16},
        },
        margin={"t": 60, "b": 20, "l": 20, "r": 20},
        xaxis={"visible": False},
        yaxis={"visible": False},
    )

    # Add colorbar
    fig.add_trace(
        go.Scatter(
            x=[],
            y=[],
            mode="markers",
            marker={
                "colorscale": colorscale,
                "cmin": min_val,
                "cmax": max_val,
                "colorbar": {
                    "title": {"text": "kW", "side": "right"},
                    "thickness": 12,
                    "len": 0.6,
                    "y": 0.5,
                },
                "showscale": True,
            },
            showlegend=False,
            hoverinfo="none",
        )
    )

    return fig


def _render_polar_load_heatmap(
    heating_loads: dict[str, list[float]],
    cooling_loads: dict[str, list[float]],
    run_id: str,
) -> None:
    """Render polar heatmaps showing load patterns across months and hours."""
    import numpy as np

    st.subheader("🌡️ Load Pattern Heatmap")
    st.caption(
        "Polar heatmaps at hourly resolution. Angular = day of year, radial = hour of day. "
        "Data: EnergyPlus `Zone Air System Sensible Heating/Cooling Rate`, summed across all zones."
    )

    # Check if we have data
    if not heating_loads and not cooling_loads:
        st.info("No load data available for polar heatmap")
        return

    # Sum loads across all zones
    def sum_zone_loads(loads: dict[str, list[float]]) -> list[float]:
        if not loads:
            return []
        zone_arrays = [np.array(v) for v in loads.values()]
        return np.sum(zone_arrays, axis=0).tolist()

    total_heating = sum_zone_loads(heating_loads)
    total_cooling = sum_zone_loads(cooling_loads)

    # Need 8760 hours for a full year for at least one load type
    has_cooling = len(total_cooling) >= 8760
    has_heating = len(total_heating) >= 8760

    if not has_cooling and not has_heating:
        st.info("Insufficient data for polar heatmap (requires full year)")
        return

    # Month range selector
    month_names = [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
        "Jul",
        "Aug",
        "Sep",
        "Oct",
        "Nov",
        "Dec",
    ]

    col_range, _ = st.columns([2, 1])
    with col_range:
        month_range = st.select_slider(
            "Month Range",
            options=month_names,
            value=("Jan", "Dec"),
            key=f"polar_month_range_{run_id}",
        )

    start_month = month_names.index(month_range[0])
    end_month = month_names.index(month_range[1])

    # Create side-by-side charts
    col_cool, col_heat = st.columns(2)

    with col_cool:
        if has_cooling:
            fig_cool = _create_polar_heatmap_figure(
                total_cooling, "cooling", start_month, end_month
            )
            if fig_cool:
                st.plotly_chart(fig_cool, use_container_width=True)
        else:
            st.info("No cooling data")

    with col_heat:
        if has_heating:
            fig_heat = _create_polar_heatmap_figure(
                total_heating, "heating", start_month, end_month
            )
            if fig_heat:
                st.plotly_chart(fig_heat, use_container_width=True)
        else:
            st.info("No heating data")


def _render_peak_load_breakdown(client: APIClient, run_id: str) -> None:
    """Render interactive peak load component breakdown visualization."""
    st.subheader("🔍 Peak Load Breakdown")
    st.caption(
        "Interactive breakdown of what drives peak cooling and heating loads. "
        "Select a zone and load type to see component-level details."
    )

    try:
        peak_data = _cached_get_peak_load_components(client.base_url, run_id)

        if not peak_data:
            st.info("Peak load component data not available")
            return

        # Get available load types and zones
        available_load_types = list(peak_data.keys())
        if not available_load_types:
            st.info("No peak load data found")
            return

        # Create controls in columns
        col_load, col_zone = st.columns(2)

        with col_load:
            load_type = st.radio(
                "Load Type",
                options=available_load_types,
                format_func=lambda x: "🔥 Heating" if x == "heating" else "❄️ Cooling",
                horizontal=True,
                key=f"peak_load_type_{run_id}",
            )

        # Get zones for selected load type
        load_data = peak_data.get(load_type, {})
        zones = load_data.get("zones", [])

        if not zones:
            st.info(f"No {load_type} peak data available")
            return

        zone_names = [z["zone_name"] for z in zones]

        with col_zone:
            selected_zone = st.selectbox(
                "Zone",
                options=zone_names,
                key=f"peak_zone_{run_id}",
                help="Select 'Total Facility' for whole-building view or individual zones",
            )

        # Find selected zone data
        zone_data = next((z for z in zones if z["zone_name"] == selected_zone), None)
        if not zone_data:
            st.warning("Selected zone data not found")
            return

        # Display time of peak
        time_of_peak = zone_data.get("time_of_peak", "Unknown")
        total_load_kw = zone_data.get("total_load_w", 0) / 1000

        # Info metrics
        metric_cols = st.columns(3)
        with metric_cols[0]:
            st.metric("Time of Peak", time_of_peak)
        with metric_cols[1]:
            st.metric(
                f"Total {load_type.title()} Load",
                f"{total_load_kw:.1f} kW",
            )
        with metric_cols[2]:
            # Calculate tons for cooling
            if load_type == "cooling":
                tons = zone_data.get("total_load_w", 0) / 3517
                st.metric("Cooling Capacity", f"{tons:.1f} tons")
            else:
                st.metric("", "")

        # Get components and prepare data for visualization
        components = zone_data.get("components", [])
        if not components:
            st.info("No component breakdown available")
            return

        # Define category colors
        category_colors = {
            "internal": "#FF6B6B",  # Warm red for internal gains
            "envelope": "#4ECDC4",  # Teal for envelope
            "infiltration": "#95E1D3",  # Light green for infiltration
            "other": "#A8A8A8",  # Gray for other
        }

        # Prepare data for horizontal bar chart
        component_names = []
        component_values = []
        component_colors = []
        component_categories = []
        component_percentages = []

        # Calculate total for percentages (absolute values for both heating and cooling)
        total_absolute = sum(abs(c["value_w"]) for c in components)

        for comp in components:
            name = comp["name"]
            value = comp["value_w"]
            category = comp["category"]

            # For display: use absolute value but show sign in label
            abs_value = abs(value) / 1000  # Convert to kW

            # Skip very small values
            if abs_value < 0.1:
                continue

            # For heating, losses are negative - show as positive bars
            # For cooling, gains are positive
            display_value = abs_value

            percentage = (abs(value) / total_absolute * 100) if total_absolute > 0 else 0

            # Add sign indicator for clarity
            if load_type == "heating" and value < 0:
                label = f"{name} (loss)"
            elif load_type == "cooling" and value > 0:
                label = f"{name} (gain)"
            else:
                label = name

            component_names.append(label)
            component_values.append(display_value)
            component_colors.append(category_colors.get(category, category_colors["other"]))
            component_categories.append(category)
            component_percentages.append(percentage)

        # Create horizontal bar chart
        fig = go.Figure()

        # Add bars
        fig.add_trace(
            go.Bar(
                y=component_names,
                x=component_values,
                orientation="h",
                marker_color=component_colors,
                text=[
                    f"{v:.1f} kW ({p:.1f}%)"
                    for v, p in zip(component_values, component_percentages, strict=True)
                ],
                textposition="auto",
                hovertemplate="<b>%{y}</b><br>Load: %{x:.1f} kW<extra></extra>",
            )
        )

        # Update layout
        title_text = f"{'Heating' if load_type == 'heating' else 'Cooling'} Peak Load Components - {selected_zone}"
        fig.update_layout(
            title=title_text,
            xaxis_title="Load (kW)",
            yaxis_title="",
            height=max(300, len(component_names) * 40 + 100),  # Dynamic height based on components
            showlegend=False,
            yaxis={"categoryorder": "total ascending"},  # Sort by value
            margin={"l": 200},  # Extra left margin for labels
        )

        st.plotly_chart(fig, use_container_width=True)

        # Add category legend
        with st.expander("📊 Category Legend", expanded=False):
            legend_cols = st.columns(4)
            categories_shown = set(component_categories)
            category_labels = {
                "internal": "Internal Gains (lights, equipment, people)",
                "envelope": "Envelope (walls, roof, windows)",
                "infiltration": "Infiltration & Air Transfer",
                "other": "Other",
            }
            for i, (cat, label) in enumerate(category_labels.items()):
                if cat in categories_shown:
                    with legend_cols[i % 4]:
                        color = category_colors[cat]
                        st.markdown(
                            f'<span style="color:{color}">●</span> {label}',
                            unsafe_allow_html=True,
                        )

    except Exception as e:
        st.warning(f"Could not load peak load breakdown: {e}")


def _render_calculator_export(
    client: APIClient, run_id: str, selected_period: str | None, run: dict[str, Any]
) -> None:
    """Render EoL Calculator export section with copy-to-clipboard."""
    st.subheader("📤 Export to EoL Calculator")

    with st.expander("ℹ️ How to use this export", expanded=False):
        st.markdown("""
**Purpose:** Export simulation results to populate the HVAC End-of-Life Calculator spreadsheet.

**Steps:**
1. Fill in the export configuration fields below
2. Click **Generate Export Data** to create the export
3. For each tab (HeatingZoneSplits, CoolingZoneSplits, etc.):
   - Click inside the text area
   - Select all text (Ctrl+A / Cmd+A)
   - Copy (Ctrl+C / Cmd+C)
   - Open the corresponding tab in the EoL Calculator spreadsheet
   - Paste into the first empty row (Ctrl+V / Cmd+V)

**Data Format:**
- Values are normalized percentages (sum to 1.0 per space type)
- Temperature bins are 5°F increments from -15°F to 115°F
- Zone sources: Core, Perim, Ventilation_Core, Ventilation_Perim

**Space Types:**
- Automatically detected from zone names (e.g., Office_, Warehouse_, Breakroom_)
- Each space type group is normalized to 100% independently
- Example: Warehouse (Core + Perim) = 100%, Office (Core + Perim) = 100%

**Building Name:**
- Auto-generated as: `{Location}-{Template}_{Version}_{Region}-{SpaceType}`
- Example: `Boston-Logan Intl AP-AMZL_1.0_NA-Warehouse`

**Notes:**
- If ventilation data is not available from EnergyPlus, it will be estimated at 25% of total load
        """)

    # Get location from weather file if available
    default_location = ""
    params = run.get("params", {})
    weather_file_id = params.get("weather_file_id")
    if weather_file_id:
        weather_info = _cached_get_weather_file(client.base_url, weather_file_id)
        if weather_info and weather_info.get("city"):
            default_location = weather_info["city"]

    # Input fields for export configuration
    col1, col2 = st.columns(2)
    with col1:
        location = st.text_input(
            "Location",
            value=default_location,
            key=f"calc_location_{run_id}",
            help="Location name (derived from weather file, used in building_name)",
        )
    with col2:
        applicable_region = st.selectbox(
            "Region",
            options=["NA", "EU"],
            key=f"calc_region_{run_id}",
            help="Applicable region (North America or Europe)",
        )

    col3, col4 = st.columns(2)
    with col3:
        template_type = st.text_input(
            "Template Type",
            value="AMZL",
            key=f"calc_template_{run_id}",
            help="Template type identifier",
        )
    with col4:
        version = st.text_input(
            "Version",
            value="1.0",
            key=f"calc_version_{run_id}",
            help="Version identifier",
        )

    # Show preview of auto-generated building name (SpaceType is detected from zone names)
    preview_name = f"{location}-{template_type}_{version}_{applicable_region}-<SpaceType>"
    st.caption(f"**Building Name pattern:** `{preview_name}` (SpaceType auto-detected from zones)")

    if st.button("Generate Export Data", key=f"calc_export_btn_{run_id}"):
        try:
            with st.spinner("Generating calculator export..."):
                export_data = client.get_calculator_export(
                    run_id,
                    template_type=template_type,
                    version=version,
                    applicable_region=applicable_region,
                    city=location,
                    run_period_name=selected_period,
                )

            if export_data:
                # Show warnings if any
                if export_data.get("export_notes"):
                    for note in export_data["export_notes"]:
                        st.warning(f"⚠️ {note}")

                # Create tabs for each calculator sheet
                tabs = st.tabs(
                    [
                        "HeatingZoneSplits",
                        "CoolingZoneSplits",
                        "PeakHeatingZoneSplits",
                        "PeakCoolingZoneSplits",
                        "Ratios",
                    ]
                )

                with tabs[0]:
                    _render_export_tab(
                        export_data.get("heating_zone_splits", []),
                        "HeatingZoneSplits",
                        run_id,
                    )

                with tabs[1]:
                    _render_export_tab(
                        export_data.get("cooling_zone_splits", []),
                        "CoolingZoneSplits",
                        run_id,
                    )

                with tabs[2]:
                    _render_export_tab(
                        export_data.get("peak_heating_zone_splits", []),
                        "PeakHeatingZoneSplits",
                        run_id,
                    )

                with tabs[3]:
                    _render_export_tab(
                        export_data.get("peak_cooling_zone_splits", []),
                        "PeakCoolingZoneSplits",
                        run_id,
                    )

                with tabs[4]:
                    _render_ratios_tab(
                        export_data.get("ratios", []),
                        run_id,
                    )

        except Exception as e:
            st.error(f"Failed to generate export: {e}")


def _render_export_tab(rows: list[dict[str, Any]], tab_name: str, run_id: str) -> None:
    """Render a single calculator export tab with TSV data."""
    if not rows:
        st.info(f"No data available for {tab_name}")
        return

    # Get temperature bin labels from first row
    first_row = rows[0]
    bin_labels = sorted(first_row.get("bin_values", {}).keys(), key=_sort_bin_key)

    # Build TSV data (no headers - users append to existing tables)
    # Different column orders for different tabs:
    # HeatingZoneSplits/CoolingZoneSplits:
    #   building_name, SpaceType, Source, template_type, version, applicable_region, city, design_space_file
    # PeakHeatingZoneSplits/PeakCoolingZoneSplits:
    #   building_name, Source, template_type, version, applicable_region, city, space, design_space_file
    is_peak_tab = tab_name.startswith("Peak")
    tsv_lines = []

    for row in rows:
        bin_values = row.get("bin_values", {})
        if is_peak_tab:
            # Peak tabs: building_name, Source, template_type, version, applicable_region, city, space, design_space_file
            values = [
                row.get("building_name", ""),
                row.get("source", ""),
                row.get("template_type", ""),
                row.get("version", ""),
                row.get("applicable_region", ""),
                row.get("city", ""),
                row.get("space_type", ""),  # "space" column in peak tabs
                row.get("design_space_file", ""),
            ]
        else:
            # Regular tabs: building_name, SpaceType, Source, template_type, version, applicable_region, city, design_space_file
            values = [
                row.get("building_name", ""),
                row.get("space_type", ""),
                row.get("source", ""),
                row.get("template_type", ""),
                row.get("version", ""),
                row.get("applicable_region", ""),
                row.get("city", ""),
                row.get("design_space_file", ""),
            ]
        values += [f"{bin_values.get(label, 0):.6f}" for label in bin_labels]
        tsv_lines.append("\t".join(values))

    tsv_data = "\n".join(tsv_lines)

    st.text_area(
        f"📋 {tab_name} (copy and paste into Excel)",
        value=tsv_data,
        height=150,
        key=f"tsv_{tab_name}_{run_id}",
        help="Select all (Ctrl+A) and copy (Ctrl+C), then paste into the calculator spreadsheet",
    )

    # Preview as table
    with st.expander("Preview data"):
        preview_data = []
        for row in rows:
            bin_values = row.get("bin_values", {})
            if is_peak_tab:
                preview_row = {
                    "building_name": row.get("building_name", ""),
                    "Source": row.get("source", ""),
                    "space": row.get("space_type", ""),
                }
            else:
                preview_row = {
                    "building_name": row.get("building_name", ""),
                    "SpaceType": row.get("space_type", ""),
                    "Source": row.get("source", ""),
                }
            # Only show first and last few bins for readability
            for i, label in enumerate(bin_labels):
                if i < 3 or i >= len(bin_labels) - 3:
                    preview_row[label] = f"{bin_values.get(label, 0):.4f}"
                elif i == 3:
                    preview_row["..."] = "..."
            preview_data.append(preview_row)
        import pandas as pd

        st.dataframe(pd.DataFrame(preview_data), use_container_width=True)


def _render_ratios_tab(ratios: list[dict[str, Any]], run_id: str) -> None:
    """Render the Ratios tab export."""
    if not ratios:
        st.info("No ratios data available")
        return

    # Build TSV data (no headers - users append to existing tables)
    # Column order: building_name, template_version_region, template_version_region_space,
    #               template_version_region_city_space, city, design_space_file, area_ratio, cooling_ratio
    tsv_lines = []

    for row in ratios:
        values = [
            row.get("building_name", ""),
            row.get("template_version_region", ""),
            row.get("template_version_region_space", ""),
            row.get("template_version_region_city_space", ""),
            row.get("city", ""),
            row.get("design_space_file", ""),
            f"{row.get('area_ratio', 0):.4f}",
            f"{row.get('cooling_ratio', 0):.4f}",
        ]
        tsv_lines.append("\t".join(values))

    tsv_data = "\n".join(tsv_lines)

    st.text_area(
        "📋 Ratios (copy and paste into Excel)",
        value=tsv_data,
        height=100,
        key=f"tsv_ratios_{run_id}",
        help="Select all (Ctrl+A) and copy (Ctrl+C), then paste into the calculator spreadsheet",
    )


def _sort_bin_key(label: str) -> float:
    """Sort temperature bin labels by their lower bound."""
    # Extract the lower bound from labels like "[-15,-10)" or "[0,5)"
    try:
        lower = label.split(",")[0].replace("[", "").replace("(", "")
        return float(lower)
    except (ValueError, IndexError):
        return 0.0


@st.cache_data(show_spinner=False)
def _parse_timestamps(timestamps: tuple[str, ...]) -> pd.DatetimeIndex:
    """Convert EnergyPlus timestamp strings to proper datetime objects.

    EnergyPlus timestamps are formatted as "M-D H:00" (e.g., "1-15 14:00").
    EnergyPlus uses hours 1-24 (not 0-23), where hour 24 = midnight of next day.

    Uses vectorized pandas operations for performance with 8760 hourly data points.
    Reference year 2023 (non-leap year) matches EnergyPlus standard 365-day year.

    Note: Takes tuple (hashable) instead of list for Streamlit cache compatibility.
    """
    # Create DataFrame for vectorized string operations
    df = pd.DataFrame({"raw": list(timestamps)})

    # Split "M-D H:00" into components
    split = df["raw"].str.split(r"[- :]", expand=True, regex=True)
    df["month"] = pd.to_numeric(split[0], errors="coerce").fillna(1).astype(int)
    df["day"] = pd.to_numeric(split[1], errors="coerce").fillna(1).astype(int)
    # E+ uses hours 1-24, convert to 0-23 by subtracting 1
    df["hour"] = pd.to_numeric(split[2], errors="coerce").fillna(1).astype(int) - 1

    # Build base dates (at hour 0) then add hours via timedelta
    # This handles hour 24 (now 23) correctly without overflow
    base_dates = pd.to_datetime(
        {"year": 2023, "month": df["month"], "day": df["day"]}, errors="coerce"
    )
    return pd.DatetimeIndex(base_dates + pd.to_timedelta(df["hour"], unit="h"))


def _configure_timeseries_xaxis(fig: go.Figure) -> None:
    """Configure x-axis for timeseries charts with adaptive tick formatting.

    Uses Plotly's tickformatstops to show different tick formats based on zoom level:
    - Full year (8760 hours): Show months only (e.g., "Jan", "Feb")
    - Medium zoom (weeks-months): Show month and day (e.g., "Jan 15")
    - Zoomed in (days): Show date and hour (e.g., "Jan 15 14:00")
    """
    fig.update_xaxes(
        tickformatstops=[
            # When zoomed out (> ~2 months visible), show only month
            {"dtickrange": [86400000 * 60, None], "value": "%b"},
            # When showing ~1 week to ~2 months, show month + day
            {"dtickrange": [86400000 * 7, 86400000 * 60], "value": "%b %d"},
            # When showing ~1 day to ~1 week, show month + day
            {"dtickrange": [86400000, 86400000 * 7], "value": "%b %d"},
            # When showing < 1 day, show date + hour
            {"dtickrange": [3600000, 86400000], "value": "%b %d %H:%M"},
            # When showing < 1 hour, show full time
            {"dtickrange": [None, 3600000], "value": "%b %d %H:%M"},
        ],
        tickangle=0,  # Horizontal labels work better with adaptive formatting
    )


def _render_timeseries(client: APIClient, run_id: str, selected_period: str | None) -> None:
    """Render timeseries charts."""
    period_label = selected_period or "All Periods"
    st.subheader(f"📈 Timeseries Analysis ({period_label})")

    try:
        with st.spinner("Loading timeseries data..."):
            timeseries = _cached_get_timeseries(client.base_url, run_id, selected_period or None)

        if timeseries and timeseries.get("timestamps"):
            # Parse timestamps to proper datetime objects for Plotly
            parsed_timestamps = _parse_timestamps(tuple(timeseries["timestamps"]))

            # Energy consumption by fuel chart (hidden in simplified mode)
            if not settings.ui_simplified_mode:
                energy_by_fuel = timeseries.get("energy_by_fuel", {})
                if energy_by_fuel:
                    st.caption("📊 Stacked area chart - values are cumulative")
                    energy_data: dict[str, Any] = {"Timestamp": parsed_timestamps}
                    for fuel_type, values in energy_by_fuel.items():
                        energy_data[fuel_type] = values

                    energy_df = pd.DataFrame(energy_data)

                    # Sort columns by variance (low variance at bottom, high at top)
                    fuel_cols = [col for col in energy_df.columns if col != "Timestamp"]
                    variances = {col: energy_df[col].var() for col in fuel_cols}
                    sorted_fuel_cols = sorted(fuel_cols, key=lambda c: variances[c])  # type: ignore[return-value]

                    fig_energy = px.area(
                        energy_df,
                        x="Timestamp",
                        y=sorted_fuel_cols,
                        title="Hourly Energy Consumption by Fuel",
                        labels={"value": "Energy (kWh)", "variable": "Fuel Type"},
                    )
                    _configure_timeseries_xaxis(fig_energy)
                    st.plotly_chart(fig_energy, use_container_width=True)

            # Zone temperatures (hidden in simplified mode)
            if not settings.ui_simplified_mode:
                zone_temps = timeseries.get("zone_temperatures", {})
                heating_setpoints = timeseries.get("heating_setpoints", {})
                cooling_setpoints = timeseries.get("cooling_setpoints", {})
                if zone_temps:
                    st.write("**Zone Temperatures Over Time**")
                    temp_data: dict[str, Any] = {"Timestamp": parsed_timestamps}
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

                    # Add thermostat setpoint lines (dashed) if available
                    # Group by unique setpoint patterns (different space types have different setpoints)
                    def get_unique_setpoints(
                        setpoints: dict[str, list[float]],
                    ) -> dict[str, list[float]]:
                        """Group zones by unique setpoint patterns, return one per pattern."""
                        unique: dict[str, list[float]] = {}
                        seen_patterns: dict[tuple[float, ...], str] = {}
                        for zone_name, values in setpoints.items():
                            # Use first 24 values as pattern key (one day) for efficiency
                            pattern_key = tuple(values[:24]) if len(values) >= 24 else tuple(values)
                            if pattern_key not in seen_patterns:
                                seen_patterns[pattern_key] = zone_name
                                unique[zone_name] = values
                        return unique

                    # Add heating setpoints (one line per unique pattern/space type)
                    unique_heating = get_unique_setpoints(heating_setpoints)
                    heating_colors = ["orange", "coral", "darkorange"]
                    for i, (zone_name, values) in enumerate(unique_heating.items()):
                        color = heating_colors[i % len(heating_colors)]
                        fig_temp.add_scatter(
                            x=parsed_timestamps.tolist(),
                            y=values,
                            mode="lines",
                            name=f"Heating Setpoint ({zone_name})",
                            line={"dash": "dash", "color": color, "width": 1.5},
                            showlegend=True,
                        )

                    # Add cooling setpoints (one line per unique pattern/space type)
                    unique_cooling = get_unique_setpoints(cooling_setpoints)
                    cooling_colors = ["dodgerblue", "deepskyblue", "royalblue"]
                    for i, (zone_name, values) in enumerate(unique_cooling.items()):
                        color = cooling_colors[i % len(cooling_colors)]
                        fig_temp.add_scatter(
                            x=parsed_timestamps.tolist(),
                            y=values,
                            mode="lines",
                            name=f"Cooling Setpoint ({zone_name})",
                            line={"dash": "dash", "color": color, "width": 1.5},
                            showlegend=True,
                        )

                    _configure_timeseries_xaxis(fig_temp)
                    st.plotly_chart(fig_temp, use_container_width=True)

            # Polar load heatmap (hidden in simplified mode)
            if not settings.ui_simplified_mode:
                heating_loads = timeseries.get("heating_loads", {})
                cooling_loads = timeseries.get("cooling_loads", {})
                _render_polar_load_heatmap(heating_loads, cooling_loads, run_id)

            # Heating and cooling loads
            heating_loads = timeseries.get("heating_loads", {})
            cooling_loads = timeseries.get("cooling_loads", {})

            if heating_loads or cooling_loads:
                # Toggle for load duration curve view
                show_duration_curve = st.toggle(
                    "Show as Load Duration Curve",
                    value=False,
                    key=f"duration_curve_{run_id}",
                    help="Sort loads by magnitude (descending) instead of time",
                )
                st.caption("📊 Stacked area chart - values are cumulative")

                col_load1, col_load2 = st.columns(2)

                with col_load1:
                    if heating_loads:
                        heat_data: dict[str, Any] = {}
                        for zone_name, loads in heating_loads.items():
                            # Convert W to kW
                            heat_data[zone_name] = [v / 1000 for v in loads]

                        heat_df = pd.DataFrame(heat_data)

                        # Sort columns by variance (low variance at bottom)
                        heat_cols = list(heat_df.columns)
                        heat_variances = {col: heat_df[col].var() for col in heat_cols}
                        sorted_heat_cols = sorted(heat_cols, key=lambda c: heat_variances[c])  # type: ignore[return-value]

                        if show_duration_curve:
                            # Sort each column independently (descending) for duration curve
                            for col in heat_cols:
                                heat_df[col] = heat_df[col].sort_values(ascending=False).values
                            heat_df["Hours"] = range(1, len(heat_df) + 1)
                            x_col = "Hours"
                            title = "Heating Load Duration Curve"
                            x_label = "Hours"
                        else:
                            heat_df["Timestamp"] = parsed_timestamps
                            x_col = "Timestamp"
                            title = "Heating Loads by Zone"
                            x_label = "Time"

                        fig_heat = px.area(
                            heat_df,
                            x=x_col,
                            y=sorted_heat_cols,
                            title=title,
                            labels={"value": "Load (kW)", "variable": "Zone", x_col: x_label},
                        )
                        if not show_duration_curve:
                            _configure_timeseries_xaxis(fig_heat)
                        st.plotly_chart(fig_heat, use_container_width=True)

                with col_load2:
                    if cooling_loads:
                        cool_data: dict[str, Any] = {}
                        for zone_name, loads in cooling_loads.items():
                            # Convert W to kW
                            cool_data[zone_name] = [v / 1000 for v in loads]

                        cool_df = pd.DataFrame(cool_data)

                        # Sort columns by variance (low variance at bottom)
                        cool_cols = list(cool_df.columns)
                        cool_variances = {col: cool_df[col].var() for col in cool_cols}
                        sorted_cool_cols = sorted(cool_cols, key=lambda c: cool_variances[c])  # type: ignore[return-value]

                        if show_duration_curve:
                            # Sort each column independently (descending) for duration curve
                            for col in cool_cols:
                                cool_df[col] = cool_df[col].sort_values(ascending=False).values
                            cool_df["Hours"] = range(1, len(cool_df) + 1)
                            x_col = "Hours"
                            title = "Cooling Load Duration Curve"
                            x_label = "Hours"
                        else:
                            cool_df["Timestamp"] = parsed_timestamps
                            x_col = "Timestamp"
                            title = "Cooling Loads by Zone"
                            x_label = "Time"

                        fig_cool = px.area(
                            cool_df,
                            x=x_col,
                            y=sorted_cool_cols,
                            title=title,
                            labels={"value": "Load (kW)", "variable": "Zone", x_col: x_label},
                        )
                        if not show_duration_curve:
                            _configure_timeseries_xaxis(fig_cool)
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
        artifacts = _cached_list_artifacts(client.base_url, run_id)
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
