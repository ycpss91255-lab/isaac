"""Exceptions raised by the devkit during USD sensor classification."""


class IsaacDevkitError(Exception):
    """Base class for all isaac_devkit errors."""


class SensorTypeError(IsaacDevkitError, ValueError):
    """An authored USD sensor lacks the information needed to classify it."""
