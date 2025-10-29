"""Tests for EnergyPlus environment preparation."""

from pathlib import Path

import pytest

from simulator.energyplus_env import EnergyPlusImportError, ensure_energyplus_api_available


def test_ensure_energyplus_api_available_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Should raise when installation dir lacks Python bindings."""
    # Point to temp directory without Python bindings
    tmp_dir = Path(pytest.getfixturevalue("tmp_path"))  # type: ignore[attr-defined]
    monkeypatch.setenv("ENERGYPLUS_INSTALL_DIR", str(tmp_dir))

    with pytest.raises(EnergyPlusImportError):
        ensure_energyplus_api_available()


def test_ensure_energyplus_api_available_success(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Should succeed when Python bindings are present (mock minimal package)."""
    install_dir = tmp_path / "EnergyPlus"
    python_dir = install_dir / "Python" / "pyenergyplus"
    python_dir.mkdir(parents=True)
    # Create minimal api.py to satisfy import
    (python_dir / "api.py").write_text("class EnergyPlusAPI: pass\n")
    monkeypatch.setenv("ENERGYPLUS_INSTALL_DIR", str(install_dir))

    ensure_energyplus_api_available()  # Should not raise
