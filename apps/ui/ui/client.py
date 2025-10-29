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
        return response.json()

    def create_run(self, params: dict[str, Any], user: str | None = None) -> dict[str, Any]:
        """Submit a new simulation run."""
        payload = {"params": params}
        if user:
            payload["user"] = user

        response = self.session.post(f"{self.base_url}/runs", json=payload)
        response.raise_for_status()
        return response.json()

    def get_run(self, run_id: str) -> dict[str, Any]:
        """Get run status and results."""
        response = self.session.get(f"{self.base_url}/runs/{run_id}")
        response.raise_for_status()
        return response.json()

    def list_runs(self, skip: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        """List all simulation runs."""
        response = self.session.get(
            f"{self.base_url}/runs",
            params={"skip": skip, "limit": limit},
        )
        response.raise_for_status()
        return response.json()

    def get_zone_results(self, run_id: str) -> list[dict[str, Any]]:
        """Get zone results for a specific run."""
        response = self.session.get(
            f"{self.base_url}/zones",
            params={"run_id": run_id},
        )
        response.raise_for_status()
        return response.json()

    def list_artifacts(self, run_id: str) -> list[dict[str, Any]]:
        """List artifacts for a specific run."""
        response = self.session.get(
            f"{self.base_url}/artifacts",
            params={"run_id": run_id},
        )
        response.raise_for_status()
        return response.json()

    def download_artifact_url(self, artifact_id: int) -> str:
        """Get download URL for an artifact."""
        return f"{self.base_url}/artifacts/{artifact_id}/download"
