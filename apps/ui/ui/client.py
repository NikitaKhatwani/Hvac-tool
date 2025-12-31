"""API client for communicating with the backend."""

from typing import Any

import requests

from core.config import get_settings

settings = get_settings()


class APIClient:
    """Client for EnergyPlus platform API."""

    def __init__(self, base_url: str | None = None, token: str | None = None):
        """Initialize API client."""
        if base_url is None:
            api_host = settings.api_host
            api_port = settings.api_port
            # Use /api prefix only if connecting to ALB (not localhost)
            prefix = "/api" if "amazonaws.com" in api_host or api_host.startswith("quest-") else ""
            base_url = f"http://{api_host}:{api_port}{prefix}"
        self.base_url = base_url
        self.session = requests.Session()
        if token:
            self.set_token(token)

    def set_token(self, token: str | None) -> None:
        """Attach or clear bearer token for subsequent requests."""
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"
        else:
            self.session.headers.pop("Authorization", None)

    def health_check(self) -> dict[str, Any]:
        """Check API health."""
        response = self.session.get(f"{self.base_url}/healthz")
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def create_run(self, params: dict[str, Any], user: str | None = None) -> dict[str, Any]:
        """Submit a new simulation run."""
        payload: dict[str, Any] = {"params": params}
        if user:
            payload["user"] = user

        response = self.session.post(f"{self.base_url}/runs", json=payload)
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def get_run(self, run_id: str) -> dict[str, Any]:
        """Get run status and results."""
        response = self.session.get(f"{self.base_url}/runs/{run_id}")
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def get_run_progress(self, run_id: str) -> dict[str, Any]:
        """Get live progress of a running simulation."""
        response = self.session.get(f"{self.base_url}/runs/{run_id}/progress")
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        """Cancel a pending or running simulation."""
        response = self.session.post(f"{self.base_url}/runs/{run_id}/cancel")
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def list_runs(self, skip: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        """List all simulation runs."""
        response = self.session.get(
            f"{self.base_url}/runs",
            params={"skip": skip, "limit": limit},
        )
        response.raise_for_status()
        result: list[dict[str, Any]] = response.json()
        return result

    def get_zone_results(self, run_id: str) -> list[dict[str, Any]]:
        """Get zone results for a specific run."""
        response = self.session.get(
            f"{self.base_url}/zones",
            params={"run_id": run_id},
        )
        response.raise_for_status()
        result: list[dict[str, Any]] = response.json()
        return result

    def get_calculator_export(
        self,
        run_id: str,
        template_type: str = "AMZL",
        version: str = "1.0",
        applicable_region: str = "NA",
        city: str = "",
        run_period_name: str | None = None,
    ) -> dict[str, Any]:
        """Get calculator export data for a specific run.

        Space types are automatically detected from zone names (Warehouse, Office, etc.).
        Each space type group is normalized to 100% independently.

        Building name is auto-generated as: {Location}-{Template}_{Version}_{Region}-{SpaceType}

        Args:
            run_id: Run ID
            template_type: Template type identifier (default: AMZL)
            version: Version identifier (default: 1.0)
            applicable_region: Region - NA or EU (default: NA)
            city: Location name (default: derived from weather file)
            run_period_name: Optional run period to filter by

        Returns:
            Calculator export data with zone splits and ratios
        """
        params: dict[str, Any] = {
            "template_type": template_type,
            "version": version,
            "applicable_region": applicable_region,
        }
        if city:
            params["city"] = city
        if run_period_name:
            params["run_period_name"] = run_period_name

        response = self.session.get(
            f"{self.base_url}/runs/{run_id}/calculator-export",
            params=params,
        )
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def get_timeseries(self, run_id: str, run_period_name: str | None = None) -> dict[str, Any]:
        """Get timeseries data for a specific run, optionally filtered by RunPeriod."""
        params = {}
        if run_period_name:
            params["run_period_name"] = run_period_name
        response = self.session.get(f"{self.base_url}/timeseries/{run_id}", params=params)
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def get_peak_load_components(self, run_id: str) -> dict[str, Any]:
        """Get peak cooling and heating load component breakdowns.

        Returns component-level breakdowns showing what drives peak loads,
        for both individual zones and the whole facility.

        Response format:
        {
            "cooling": {
                "load_type": "cooling",
                "zones": [
                    {
                        "zone_name": "Total Facility",
                        "time_of_peak": "09-JUL-08:00",
                        "total_load_w": 355570.0,
                        "components": [
                            {"name": "Walls & Roof", "value_w": 83122.5, "category": "envelope"},
                            {"name": "Lighting", "value_w": 95120.0, "category": "internal"},
                            ...
                        ]
                    },
                    ...
                ]
            },
            "heating": {...}
        }
        """
        response = self.session.get(f"{self.base_url}/timeseries/{run_id}/peak-load-components")
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def list_artifacts(self, run_id: str) -> list[dict[str, Any]]:
        """List artifacts for a specific run."""
        response = self.session.get(
            f"{self.base_url}/artifacts",
            params={"run_id": run_id},
        )
        response.raise_for_status()
        result: list[dict[str, Any]] = response.json()
        return result

    def download_artifact_bytes(self, artifact_id: int) -> bytes:
        """Fetch artifact content with authorization headers applied."""
        response = self.session.get(
            f"{self.base_url}/artifacts/{artifact_id}/download",
            stream=True,
        )
        response.raise_for_status()
        return response.content

    # Weather file methods
    def search_weather_files(
        self,
        q: str | None = None,
        climate_zone: str | None = None,
        country: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Search weather files with filters."""
        params: dict[str, Any] = {"skip": skip, "limit": limit}
        if q:
            params["q"] = q
        if climate_zone:
            params["climate_zone"] = climate_zone
        if country:
            params["country"] = country

        response = self.session.get(f"{self.base_url}/weather/search", params=params)
        response.raise_for_status()
        result: list[dict[str, Any]] = response.json()
        return result

    def get_weather_file(self, weather_id: str) -> dict[str, Any]:
        """Get weather file metadata by ID."""
        response = self.session.get(f"{self.base_url}/weather/{weather_id}")
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def upload_weather_file(self, file_content: bytes, filename: str) -> dict[str, Any]:
        """Upload a custom EPW weather file."""
        files = {"file": (filename, file_content, "text/plain")}
        response = self.session.post(f"{self.base_url}/weather/upload", files=files)
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def get_weather_stats(self) -> dict[str, Any]:
        """Get statistics about weather file library."""
        response = self.session.get(f"{self.base_url}/weather/stats")
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def list_climate_zones(self) -> list[str]:
        """List all available climate zones."""
        response = self.session.get(f"{self.base_url}/weather/climate-zones")
        response.raise_for_status()
        result: list[str] = response.json()
        return result

    def list_countries(self) -> list[str]:
        """List all available countries."""
        response = self.session.get(f"{self.base_url}/weather/countries")
        response.raise_for_status()
        result: list[str] = response.json()
        return result

    def download_weather_file_bytes(self, weather_id: str) -> bytes:
        """Fetch weather file content honoring authorization headers."""
        response = self.session.get(
            f"{self.base_url}/weather/{weather_id}/download",
            stream=True,
        )
        response.raise_for_status()
        return response.content

    def get_design_days(self, weather_id: str) -> dict[str, Any]:
        """
        Get available design days for a weather file.

        Returns design days grouped by type (heating/cooling) with defaults.

        Response format:
        {
            "heating": [{"name": "...", "condition_type": "Ann Htg 99% Condns DB", ...}, ...],
            "cooling": [{"name": "...", "condition_type": "Ann Clg 1% Condns DB=>MWB", ...}, ...],
            "defaults": {"heating": [...], "cooling": [...]}
        }
        """
        response = self.session.get(f"{self.base_url}/weather/{weather_id}/design-days")
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    # Template methods
    def list_templates(self) -> list[str]:
        """List all available IDF templates.

        Returns:
            List of template names (e.g., ["AMZL_v0"])
        """
        response = self.session.get(f"{self.base_url}/templates")
        response.raise_for_status()
        result: list[str] = response.json()
        return result

    def get_template_metadata(self, template_name: str) -> dict[str, Any]:
        """Get template metadata including space types and default parameters.

        Response format:
        {
            "template_name": "AMZL_v0",
            "space_types": ["Office", "Warehouse"],
            "default_params": {"Office": {...}, "Warehouse": {...}}
        }
        """
        response = self.session.get(f"{self.base_url}/templates/{template_name}/metadata")
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result


def get_client() -> APIClient:
    """Return an API client configured with the current Streamlit session token."""
    try:
        import streamlit as st
    except ModuleNotFoundError as exc:  # pragma: no cover - only used inside Streamlit
        raise RuntimeError("Streamlit is required to build the UI client") from exc

    token = st.session_state.get("api_token")
    client: APIClient | None = st.session_state.get("_api_client")
    if client is None:
        client = APIClient(token=token)
        st.session_state["_api_client"] = client
    else:
        client.set_token(token)
    return client
