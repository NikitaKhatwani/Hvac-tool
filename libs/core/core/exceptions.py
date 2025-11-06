"""Shared exceptions for the EnergyPlus simulation platform."""


class CancellationError(Exception):
    """Raised when a simulation is cancelled by user request."""


class SimulationError(Exception):
    """Raised when a simulation fails."""

    pass
