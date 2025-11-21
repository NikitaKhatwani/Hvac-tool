"""Main Streamlit entry point with programmatic navigation."""

import streamlit as st

from core.config import get_settings
from ui.client import get_client

settings = get_settings()

st.set_page_config(
    page_title="EnergyPlus Platform",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Token configuration in sidebar (only when auth is enabled)
if settings.auth_enabled:
    with st.sidebar:
        st.header("🔐 API Token")
        if "api_token" not in st.session_state:
            st.session_state["api_token"] = ""

        token_input = st.text_input(
            "Bearer Token",
            value=st.session_state.get("api_token", ""),
            type="password",
            help="Token is stored in memory for this session only.",
            key="api_token_input",
        )

        token_clean = token_input.strip() if token_input else ""
        st.session_state["api_token"] = token_clean

        # Ensure client is updated with token
        get_client()

        if token_clean:
            st.success("✓ Token set")
        else:
            st.info("No token set")

# Build page list based on feature flags
pages = [
    st.Page("pages/unified_simulation.py", title="Simulation", icon="🔬", default=True),
    st.Page("pages/results.py", title="Results", icon="📊"),
    st.Page("pages/runs_history.py", title="History", icon="📜"),
]

# Only include these pages when not in simplified mode
if not settings.ui_simplified_mode:
    pages.append(st.Page("pages/design_space.py", title="Design Space", icon="🎨"))
    pages.append(st.Page("pages/weather_files.py", title="Weather Files", icon="🌦️"))

# Run the navigation
pg = st.navigation(pages)
pg.run()
