"""EnergyPlus environment preparation utilities.

Ensures that the EnergyPlus Python bindings (pyenergyplus) are importable by
adding the installation's Python folder to sys.path. The EnergyPlus installer
ships a 'Python' directory containing the package.
"""

from __future__ import annotations

import sys
from pathlib import Path

from core.config import get_settings
from core.logging import get_logger

logger = get_logger(__name__)


class EnergyPlusImportError(RuntimeError):
    """Raised when EnergyPlus Python bindings cannot be imported."""


def ensure_energyplus_api_available() -> None:
    """Ensure pyenergyplus is importable.

    Strategy:
    1. Read install dir from settings.energyplus_install_dir (env ENERGYPLUS_INSTALL_DIR).
    2. Append potential binding directories:
       - <install_dir>/Python
       - <install_dir>/python (case variant)
    3. Attempt import of `pyenergyplus.api`.
    4. Raise EnergyPlusImportError with actionable guidance if import fails.
    """
    settings = get_settings()
    install_dir = Path(settings.energyplus_install_dir).expanduser().resolve()

    added: list[str] = []
    if install_dir.exists() and install_dir.is_dir() and str(install_dir) not in sys.path:
        sys.path.append(str(install_dir))
        added.append(str(install_dir))

    if added:
        logger.debug("energyplus_sys_path_extended", added=added)
    else:
        logger.debug("energyplus_no_candidate_dirs_found", install_dir=str(install_dir))

    try:
        import pyenergyplus.api  # type: ignore  # noqa: F401
    except Exception as e:  # noqa: BLE001
        raise EnergyPlusImportError(
            "Could not import pyenergyplus.api. Set ENERGYPLUS_INSTALL_DIR to the EnergyPlus root; expected a subdirectory."
        ) from e


__all__ = ["ensure_energyplus_api_available", "EnergyPlusImportError"]
