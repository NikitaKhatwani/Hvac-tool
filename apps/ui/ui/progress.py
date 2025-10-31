"""Progress tracking utilities for simulation runs."""

import time
from typing import Any

import streamlit as st

from ui.client import APIClient


def poll_simulation_progress(
    run_id: str,
    client: APIClient,
    max_iterations: int = 300,
    poll_interval: float = 2.0,
    show_progress_bar: bool = True,
) -> dict[str, Any]:
    """Poll simulation progress until completion or timeout.

    Args:
        run_id: The run ID to poll
        client: APIClient instance
        max_iterations: Maximum number of polling iterations (default: 300 ~10 minutes at 2s)
        poll_interval: Seconds to wait between polls (default: 2.0)
        show_progress_bar: Whether to display a Streamlit progress bar (default: True)

    Returns:
        Final progress state dict with keys: state, current, total, status
    """
    progress_bar = st.progress(0.0) if show_progress_bar else None
    status_placeholder = st.empty()

    final_progress = {
        "state": "UNKNOWN",
        "current": 0,
        "total": 100,
        "status": "Polling timed out",
    }

    for _ in range(max_iterations):
        try:
            progress = client.get_run_progress(run_id)
            final_progress = progress

            current = progress.get("current", 0)
            total = progress.get("total", 100)
            message = progress.get("status", "...")
            state = progress.get("state", "PENDING")

            # Update UI
            pct = current / total if total > 0 else 0
            if progress_bar:
                progress_bar.progress(min(max(pct, 0.0), 1.0))
            # Message already includes progress info for multi-environment tracking
            status_placeholder.text(message or f"Progress: {int(current)}%")

            # Check for terminal states
            if state in {"COMPLETED", "FAILED", "SUCCESS"}:
                break

            time.sleep(poll_interval)

        except Exception as e:
            status_placeholder.error(f"Polling error: {e}")
            break

    # Clear progress bar on completion
    if progress_bar:
        if final_progress.get("state") == "COMPLETED":
            progress_bar.progress(1.0)
        progress_bar.empty()

    return final_progress
