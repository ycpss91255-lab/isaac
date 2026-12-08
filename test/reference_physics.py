"""Acceptance contract for the Cartpole USD shipped in the Isaac Sim image."""

import math
from pathlib import Path

CARTPOLE = (Path("/isaac-sim/exts/isaacsim.pip.newton")
            / "pip_prebundle/newton/tests/assets/cartpole_mjc.usda")
CARTPOLE_SHA256 = "74036911680682c6d698cc0a46f8913403ee9a0cd2071f1379b9b50a0c980110"


def assert_physics_run(report, engine):
    """Require a real, finite trajectory on the pinned stage in the requested backend."""
    assert report["engine"] == engine
    assert report["usd"] == str(CARTPOLE)
    assert report["sha256"] == CARTPOLE_SHA256
    assert report["default_prim"] == "/test_cartpole"
    assert report["physics_steps"] > 0
    seconds = report["simulation_seconds"]
    assert math.isfinite(seconds) and seconds >= 10
    assert report["samples"] > 1
    assert report["nonfinite_samples"] == 0
    travel = report["max_hinge_travel_rad"]
    assert math.isfinite(travel) and travel > 0.01
