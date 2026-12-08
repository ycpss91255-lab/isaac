"""Observe the full Kit desktop during the GUI runtime test."""

import time


def wait_for_gui(sample, advance, rebuild_menus, *, timeout=600, clock=time.monotonic):
    """Wait until the Cube menu, Stage and Viewport are available together."""
    raise NotImplementedError("GUI readiness polling is not implemented")
