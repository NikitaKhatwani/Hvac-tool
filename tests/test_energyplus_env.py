"""Tests for EnergyPlus environment preparation."""

from pathlib import Path

import pytest

from core.config import get_settings
from simulator.energyplus_env import EnergyPlusImportError, ensure_energyplus_api_available


def test_ensure_energyplus_api_available_missing(tmp_path: Path) -> None:
    """Should raise when installation dir lacks Python bindings."""
    # Point to temp directory without Python bindings
    settings = get_settings()
    settings.energyplus_install_dir = str(tmp_path)

    with pytest.raises(EnergyPlusImportError):
        ensure_energyplus_api_available()


def test_ensure_energyplus_api_available_success(tmp_path: Path) -> None:
    """Should succeed when Python bindings are present (mock minimal package)."""
    install_dir = tmp_path / "EnergyPlus"
    python_dir = install_dir / "pyenergyplus"
    python_dir.mkdir(parents=True)
    # Create minimal api.py to satisfy import
    (python_dir / "api.py").write_text("class EnergyPlusAPI: pass\n")
    settings = get_settings()
    settings.energyplus_install_dir = install_dir.as_posix()

    ensure_energyplus_api_available()  # Should not raise
