"""Runs history page."""

import pandas as pd
import streamlit as st

from ui.client import get_client

"""Render the runs history page."""
st.title("📜 Runs History")

client = get_client()

# Filters
col1, col2 = st.columns([3, 1])
with col1:
    st.write("View all simulation runs")
with col2:
    if st.button("🔄 Refresh"):
        st.rerun()

try:
    # Fetch runs
    with st.spinner("Loading runs..."):
        runs = client.list_runs(limit=50)

    if not runs:
        st.info("No runs found. Submit a simulation from the Design Space page.")

    # Convert to DataFrame
    runs_df = pd.DataFrame(
        [
            {
                "Run ID": r["id"],
                "Status": r["status"],
                "Created": r["created_at"][:19],
                "User": r.get("user", "anonymous"),
                "Runtime (s)": r.get("runtime_seconds", 0) if r.get("runtime_seconds") else "-",
            }
            for r in runs
        ]
    )

    # Display summary stats
    col_a, col_b, col_c, col_d = st.columns(4)
    with col_a:
        st.metric("Total Runs", len(runs))
    with col_b:
        completed = sum(1 for r in runs if r["status"] == "completed")
        st.metric("Completed", completed)
    with col_c:
        running = sum(1 for r in runs if r["status"] == "running")
        st.metric("Running", running)
    with col_d:
        failed = sum(1 for r in runs if r["status"] == "failed")
        st.metric("Failed", failed)

    # Display runs table
    st.subheader("All Runs")

    # Add color coding for status
    def color_status(val: str) -> str:
        """Color code status values."""
        colors = {
            "completed": "background-color: #90EE90",
            "running": "background-color: #FFFFE0",
            "pending": "background-color: #E0E0E0",
            "failed": "background-color: #FFB6C1",
            "cancelling": "background-color: #FFD700",
            "cancelled": "background-color: #D3D3D3",
        }
        return colors.get(val, "")

    # Style status column (applymap sometimes missing in stubs; fallback to apply)
    styled_df = runs_df.style.apply(
        lambda col: [color_status(v) for v in col] if col.name == "Status" else ["" for _ in col],  # pyright: ignore[reportUnknownLambdaType]
        axis=0,
    )
    st.dataframe(styled_df, width="stretch", height=400)

    # Run details expander
    st.subheader("Run Details")
    selected_run_id = st.selectbox(
        "Select a run to view details",
        options=[r["id"] for r in runs],
        format_func=lambda x: f"{x[:8]}... ({next(r['status'] for r in runs if r['id'] == x)})",
    )

    if selected_run_id:
        run = client.get_run(selected_run_id)

        col_x, col_y = st.columns([2, 1])

        with col_x:
            st.json(run)

        with col_y:
            st.markdown("**Actions**")

            # View results button
            if st.button("👁️ View Results"):
                st.session_state["last_run_id"] = selected_run_id
                st.info("Go to the Results page to view full details")

            # Cancel button (only for pending/running runs)
            if run["status"] in ["pending", "running"] and st.button(
                "🛑 Cancel Run", type="secondary"
            ):
                try:
                    result = client.cancel_run(selected_run_id)
                    message = result.get("message") or "Cancellation requested successfully"
                    st.success(f"Cancellation requested: {message}")
                    st.rerun()
                except Exception as cancel_err:
                    st.error(f"Failed to cancel run: {cancel_err}")

            # Download IDF button
            try:
                artifacts = client.list_artifacts(selected_run_id)
                artifact_cache = st.session_state.setdefault("artifact_cache", {})
                idf_artifacts = [a for a in artifacts if a["kind"] == "idf"]

                if idf_artifacts:
                    artifact = idf_artifacts[0]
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
                            "⬇️ Download IDF",
                            data=data,
                            file_name=artifact["filename"],
                            mime="application/octet-stream",
                            key=f"run-history-idf-{artifact['id']}",
                        )
                else:
                    st.info("No IDF available")

            except Exception as e:
                st.warning(f"Could not load artifacts: {e}")

except Exception as e:
    st.error(f"Failed to load runs: {e}")
