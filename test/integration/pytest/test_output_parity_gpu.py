"""Legacy and experimental output parity on the same Jetbot scene (#590)."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

_TEST_DIR = Path(__file__).resolve().parents[2]
if str(_TEST_DIR) not in sys.path:
    sys.path.insert(0, str(_TEST_DIR))

from test_assets import fetch_test_asset  # noqa: E402

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER = Path(__file__).with_name("_output_parity_runner.py")
PYTHON_SH = "/isaac-sim/python.sh"

requires_isaac = pytest.mark.skipif(
    not Path(PYTHON_SH).exists(), reason="needs the Isaac container"
)


@requires_isaac
def test_output_parity():
    result = subprocess.run(
        [PYTHON_SH, str(RUNNER), "--repo-root", str(REPO_ROOT),
         "--robot-usd", str(fetch_test_asset("jetbot"))],
        capture_output=True, text=True, timeout=900,
    )
    out = result.stdout
    diagnostic = out[-3000:] + result.stderr[-2000:]
    assert "[PARITY RAISED]" not in out, diagnostic
    lines = out.splitlines()
    assert "[PARITY EXIT CLEAN]" in lines, diagnostic
    for tag in ("RGB", "DEPTH"):
        marker = re.search(rf"^\[PARITY {tag}\] equal=1 frames=(\d+)$", out, re.MULTILINE)
        assert marker and int(marker.group(1)) >= 1, diagnostic
    for marker in (
        "[PARITY JOINT] equal=1",
        "[PARITY IMU] equal=1",
        "[PARITY CONTIG] rgb=1 depth=1",
        "[PARITY SHAPE] rgb=480x640x3 depth=480x640",
    ):
        assert marker in lines, diagnostic
    assert re.search(r"^\[PARITY CAMPARAMS\] before=\(.+\) after=\(.+\) changed=[01]$",
                     out, re.MULTILINE), diagnostic
