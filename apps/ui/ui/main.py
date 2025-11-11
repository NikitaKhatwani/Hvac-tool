"""Main Streamlit landing page for token configuration."""

import streamlit as st

from ui.client import get_client

st.set_page_config(
    page_title="EnergyPlus Platform",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.title("EnergyPlus Simulation Platform")
st.markdown(
    "Paste a valid JWT bearer token below so the UI can talk to the API "
    "on your behalf. Tokens should include `sub`, `exp`, and optionally `roles`/`tenant`."
)

# Initialise session defaults
if "api_token" not in st.session_state:
    st.session_state["api_token"] = ""
if "api_token_input" not in st.session_state:
    st.session_state["api_token_input"] = st.session_state.get("api_token", "")

token_input = st.text_input(
    "Bearer Token",
    value=st.session_state.get("api_token_input", ""),
    type="password",
    help="Token is stored in memory for this session only. Clear the field to remove it.",
    key="api_token_input",
)

token_clean = token_input.strip() if token_input else ""
if token_clean:
    st.session_state["api_token"] = token_clean
else:
    st.session_state["api_token"] = ""

# Update shared API client headers (and ensure session client exists)
client = get_client()

token_display = st.session_state.get("api_token")
if token_display:
    st.success("Bearer token applied. Subsequent API calls will include it.")
else:
    st.info("No token set. API calls will be unauthenticated and may be rejected.")

st.divider()
st.markdown(
    "Use the sidebar to navigate to the different workflow pages. "
    "Update the token here any time it changes."
)
