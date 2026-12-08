"""Acceptance contract for the Cartpole USD shipped in the Isaac Sim image."""

import math
from pathlib import Path

CARTPOLE = Path(
    "/isaac-sim/exts/isaacsim.pip.newton/pip_prebundle/newton/tests/assets/cartpole_mjc.usda"
)
CARTPOLE_SHA256 = "74036911680682c6d698cc0a46f8913403ee9a0cd2071f1379b9b50a0c980110"


def assert_physics_run(report, engine):
    """Require a real, finite trajectory on the pinned stage in the requested backend."""
    assert report["engine"] == engine
    assert report["usd"] == str(CARTPOLE)
    assert report["sha256"] == CARTPOLE_SHA256
    assert report["default_prim"] == "/test_cartpole"
    assert report["physics_steps"] > 0
    assert math.isfinite(report["simulation_seconds"]) and report["simulation_seconds"] >= 10
    assert report["samples"] > 1
    assert report["nonfinite_samples"] == 0
    assert math.isfinite(report["max_hinge_travel_rad"]) and report["max_hinge_travel_rad"] > 0.01
