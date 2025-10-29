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
    ["Design Space", "Results", "Runs History"],
)

# Route to pages
if page == "Design Space":
    from ui.pages.design_space import render_design_space

    render_design_space()

elif page == "Results":
    from ui.pages.results import render_results

    render_results()

elif page == "Runs History":
    from ui.pages.runs_history import render_runs_history

    render_runs_history()
