class IsaacDevkitError(Exception):
    pass


class SensorTypeError(IsaacDevkitError, ValueError):
    pass
