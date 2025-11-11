"""Weather files management page."""

import pandas as pd
import streamlit as st

from ui.client import APIClient, get_client


def render_browse_tab(client: APIClient) -> None:
    """Render the browse and search tab."""
    st.subheader("Search Weather Files")

    # Search filters
    col1, col2, col3 = st.columns([2, 1, 1])

    with col1:
        search_query = st.text_input(
            "Search by location, city, or WMO station",
            placeholder="e.g., Chicago, Seattle, Boston...",
            key="weather_search",
        )

    with col2:
        # Get available countries
        try:
            countries = ["All"] + client.list_countries()
        except Exception as e:
            st.warning(f"Could not load countries: {e}")
            countries = ["All"]

        selected_country = st.selectbox(
            "Country",
            options=countries,
            key="country_filter",
        )

    with col3:
        # Get available climate zones
        try:
            climate_zones = ["All"] + client.list_climate_zones()
        except Exception as e:
            st.warning(f"Could not load climate zones: {e}")
            climate_zones = ["All"]

        selected_zone = st.selectbox(
            "Climate Zone",
            options=climate_zones,
            key="zone_filter",
        )

    col_btn1, col_btn2 = st.columns([1, 5])
    with col_btn1:
        search_clicked = st.button("🔍 Search", type="primary")
    with col_btn2:
        if st.button("🔄 Refresh"):
            st.rerun()

    # Perform search
    if search_clicked or "weather_results" not in st.session_state:
        try:
            with st.spinner("Searching weather files..."):
                results = client.search_weather_files(
                    q=search_query or None,
                    country=selected_country if selected_country != "All" else None,
                    climate_zone=selected_zone if selected_zone != "All" else None,
                    limit=100,
                )
                st.session_state["weather_results"] = results
        except Exception as e:
            st.error(f"Search failed: {e}")
            st.session_state["weather_results"] = []

    # Display results
    results = st.session_state.get("weather_results", [])

    if not results:
        st.info("No weather files found. Try adjusting your search criteria.")
        return

    st.write(f"**{len(results)} weather file(s) found**")

    # Convert to DataFrame for display
    df = pd.DataFrame(
        [
            {
                "Location": f"{r['city']}, {r.get('state', '')} {r['country']}".replace("  ", " "),
                "Climate Zone": r["climate_zone"],
                "WMO Station": r.get("wmo_station", "N/A"),
                "Source": r["source"],
                "Latitude (°)": round(r["latitude_deg"], 2),
                "Longitude (°)": round(r["longitude_deg"], 2),
                "ID": r["id"],
            }
            for r in results
        ]
    )

    # Display the table
    st.dataframe(
        df,
        width="stretch",
        height=400,
        hide_index=True,
    )

    # Weather file details
    st.subheader("Weather File Details")

    selected_location = st.selectbox(
        "Select a weather file to view details",
        options=results,
        format_func=lambda x: f"{x['city']}, {x['country']} ({x['climate_zone']}) - {x.get('wmo_station', 'N/A')}",
        key="selected_weather",
    )

    if selected_location:
        col_detail1, col_detail2 = st.columns([2, 1])

        with col_detail1:
            # Display detailed info
            st.markdown("**Location Information**")
            info_data = {
                "Location Name": selected_location["location_name"],
                "City": selected_location["city"],
                "State": selected_location.get("state", "N/A"),
                "Country": selected_location["country"],
                "Climate Zone (ASHRAE)": selected_location["climate_zone"],
                "WMO Station": selected_location.get("wmo_station", "N/A"),
                "Latitude (°)": selected_location["latitude_deg"],
                "Longitude (°)": selected_location["longitude_deg"],
                "Elevation (m)": selected_location.get("elevation_m", "N/A"),
                "Source": selected_location["source"],
                "File Size": f"{selected_location['file_size_bytes'] / 1024:.1f} KB",
            }

            for key, value in info_data.items():
                st.text(f"{key}: {value}")

        with col_detail2:
            st.markdown("**Actions**")

            # Copy ID button
            weather_id = selected_location["id"]
            st.code(weather_id, language=None)
            if st.button("📋 Copy ID"):
                st.session_state["selected_weather_id"] = weather_id
                st.success("Weather file ID copied to session!")

            weather_cache = st.session_state.setdefault("weather_file_cache", {})
            data = weather_cache.get(weather_id)
            if data is None:
                try:
                    data = client.download_weather_file_bytes(weather_id)
                    weather_cache[weather_id] = data
                except Exception as download_err:
                    st.error(f"Download failed: {download_err}")
                    data = None

            if data:
                file_name = (
                    selected_location.get("filename")
                    or f"{selected_location['city']}_{selected_location.get('wmo_station', 'weather')}.epw"
                )
                st.download_button(
                    "⬇️ Download EPW File",
                    data=data,
                    file_name=file_name,
                    mime="text/plain",
                    key=f"weather-download-{weather_id}",
                )

            # Use in simulation button
            if st.button("🏗️ Use in Simulation"):
                st.session_state["selected_weather_id"] = weather_id
                st.success("Weather file selected! Go to Design Space to create a simulation.")

        # Show raw metadata
        with st.expander("📄 View Raw Metadata"):
            st.json(selected_location)


def render_upload_tab(client: APIClient) -> None:
    """Render the upload tab."""
    st.subheader("Upload Custom Weather File")

    st.markdown(
        """
        Upload your own EPW (EnergyPlus Weather) file to use in simulations.

        **Requirements:**
        - File must be in EPW format (`.epw` extension)
        - File must contain valid weather data
        - Metadata will be automatically parsed from the file header

        **Note:** Duplicate files (based on content hash) will not be uploaded again.
        """
    )

    uploaded_file = st.file_uploader(
        "Choose an EPW file",
        type=["epw"],
        accept_multiple_files=False,
        help="Select a .epw weather file to upload",
    )

    if uploaded_file is not None:
        st.info(f"File selected: **{uploaded_file.name}** ({uploaded_file.size / 1024:.1f} KB)")

        if st.button("📤 Upload File", type="primary"):
            try:
                with st.spinner("Uploading and processing weather file..."):
                    # Read file content
                    file_content = uploaded_file.read()

                    # Upload to server
                    result = client.upload_weather_file(file_content, uploaded_file.name)

                    st.success("✅ Weather file uploaded successfully!")

                    # Display uploaded file info
                    st.subheader("Uploaded File Information")

                    col_up1, col_up2 = st.columns(2)

                    with col_up1:
                        st.markdown("**Location Details**")
                        st.text(f"Location: {result['location_name']}")
                        st.text(f"City: {result['city']}")
                        st.text(f"Country: {result['country']}")
                        st.text(f"Climate Zone: {result['climate_zone']}")
                        st.text(
                            f"Coordinates: ({result['latitude_deg']}, {result['longitude_deg']})"
                        )

                    with col_up2:
                        st.markdown("**File Details**")
                        st.text(f"Weather File ID: {result['id']}")
                        st.text(f"Source: {result['source']}")
                        st.text(f"File Size: {result['file_size_bytes'] / 1024:.1f} KB")

                        if st.button("🏗️ Use This File"):
                            st.session_state["selected_weather_id"] = result["id"]
                            st.success("Ready to use! Go to Design Space to create a simulation.")

                    # Show full response
                    with st.expander("📄 View Full Response"):
                        st.json(result)

            except Exception as e:
                st.error(f"Upload failed: {e}")
                st.warning(
                    "Make sure the file is a valid EPW file and the weather service is running."
                )


def render_stats_tab(client: APIClient) -> None:
    """Render the statistics tab."""
    st.subheader("Weather File Library Statistics")

    try:
        with st.spinner("Loading statistics..."):
            stats = client.get_weather_stats()

        # Display key metrics
        col_stat1, col_stat2, col_stat3 = st.columns(3)

        with col_stat1:
            st.metric(
                "Total Weather Files",
                stats["total_files"],
            )

        with col_stat2:
            st.metric(
                "Seeded Files",
                stats["seeded_files"],
                help="Pre-loaded weather files from climate.onebuilding.org",
            )

        with col_stat3:
            st.metric(
                "Custom/Uploaded Files",
                stats["custom_files"],
                help="User-uploaded weather files",
            )

        st.divider()

        # Fetch all files for distribution charts
        all_files = client.search_weather_files(limit=1000)

        # Get distribution by climate zone
        st.subheader("Distribution by Climate Zone")

        try:
            zone_counts = pd.DataFrame(all_files)["climate_zone"].value_counts()

            col_chart1, col_chart2 = st.columns([2, 1])

            with col_chart1:
                st.bar_chart(zone_counts)

            with col_chart2:
                st.dataframe(
                    zone_counts.reset_index().rename(
                        columns={"index": "Zone", "climate_zone": "Count"}
                    ),
                    hide_index=True,
                )

        except Exception as e:
            st.warning(f"Could not load distribution data: {e}")

        st.divider()

        # Get distribution by country
        st.subheader("Distribution by Country")

        try:
            country_counts = pd.DataFrame(all_files)["country"].value_counts().head(10)

            col_chart3, col_chart4 = st.columns([2, 1])

            with col_chart3:
                st.bar_chart(country_counts)

            with col_chart4:
                st.dataframe(
                    country_counts.reset_index().rename(
                        columns={"index": "Country", "country": "Count"}
                    ),
                    hide_index=True,
                )

        except Exception as e:
            st.warning(f"Could not load country distribution: {e}")

    except Exception as e:
        st.error(f"Failed to load statistics: {e}")
        st.warning("Make sure the weather service is running.")


"""Render the weather files page."""
st.title("🌦️ Weather Files Library")
st.markdown("Browse, search, and upload weather files for simulations.")

client = get_client()

# Create tabs for different functionality
tab1, tab2, tab3 = st.tabs(["📚 Browse & Search", "📤 Upload Custom File", "📊 Statistics"])

with tab1:
    render_browse_tab(client)

with tab2:
    render_upload_tab(client)

with tab3:
    render_stats_tab(client)
