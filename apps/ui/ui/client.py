"""API client for communicating with the backend."""

from typing import Any

import requests

from core.config import get_settings

settings = get_settings()


class APIClient:
    """Client for EnergyPlus platform API."""

    def __init__(self, base_url: str | None = None):
        """Initialize API client."""
        self.base_url = base_url or f"http://{settings.api_host}:{settings.api_port}"
        self.session = requests.Session()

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

    def get_timeseries(self, run_id: str) -> dict[str, Any]:
        """Get timeseries data for a specific run."""
        response = self.session.get(f"{self.base_url}/timeseries/{run_id}")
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

    def download_artifact_url(self, artifact_id: int) -> str:
        """Get download URL for an artifact."""
        return f"{self.base_url}/artifacts/{artifact_id}/download"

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

    def download_weather_file_url(self, weather_id: str) -> str:
        """Get download URL for a weather file."""
        return f"{self.base_url}/weather/{weather_id}/download"
