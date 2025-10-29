"""Main Streamlit application."""

import streamlit as st

st.set_page_config(
    page_title="EnergyPlus Platform",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Sidebar navigation
st.sidebar.title("EnergyPlus Platform")
page = st.sidebar.radio(
    "Navigation",
    ["Design Space", "Weather Files", "Results", "Runs History"],
)

# Route to pages
if page == "Design Space":
    from ui.pages.design_space import render_design_space

    render_design_space()

elif page == "Weather Files":
    from ui.pages.weather_files import render_weather_files

    render_weather_files()

elif page == "Results":
    from ui.pages.results import render_results

    render_results()

elif page == "Runs History":
    from ui.pages.runs_history import render_runs_history

    render_runs_history()
