"""Legacy and experimental Jetbot output parity across two Kit boots (#590)."""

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
def test_output_parity(tmp_path):
    robot_usd = fetch_test_asset("jetbot")
    for mode in ("legacy", "new"):
        result = subprocess.run(
            [PYTHON_SH, str(RUNNER), "--mode", mode, "--repo-root", str(REPO_ROOT),
             "--robot-usd", str(robot_usd), "--out-dir", str(tmp_path / mode)],
            capture_output=True, text=True, timeout=900,
        )
        diagnostic = f"{mode}\n" + result.stdout[-3000:] + result.stderr[-2000:]
        assert "[PARITY RAISED]" not in result.stdout, diagnostic
        assert "[PARITY EXIT CLEAN]" in result.stdout.splitlines(), diagnostic

    result = subprocess.run(
        [PYTHON_SH, str(RUNNER), "--mode", "compare",
         "--legacy-dir", str(tmp_path / "legacy"), "--new-dir", str(tmp_path / "new")],
        capture_output=True, text=True, timeout=900,
    )
    out = result.stdout
    lines = out.splitlines()
    diagnostic = out[-3000:] + result.stderr[-2000:]
    assert result.returncode == 0, diagnostic
    assert "[PARITY AA] legacy_op=0 new_op=0" in lines, diagnostic
    for tag in ("RGB", "DEPTH"):
        marker = re.search(
            rf"^\[PARITY {tag}\] equal=1 frames=(\d+) mismatched=0$", out, re.MULTILINE,
        )
        assert marker and int(marker.group(1)) >= 1, diagnostic
    stats = re.search(
        r"^\[PARITY STATS\] rgb_nonzero=(?P<rgb_nonzero>\d+\.\d{6}) "
        r"rgb_mean=(?P<rgb_mean>\d+\.\d{6}) rgb_std=\d+\.\d{6} "
        r"depth_finite=\d+\.\d{6} depth_unique=(?P<depth_unique>\d+)$",
        out, re.MULTILINE,
    )
    assert stats is not None, diagnostic
    assert float(stats["rgb_nonzero"]) > 0, diagnostic
    assert float(stats["rgb_mean"]) > 10, diagnostic
    assert int(stats["depth_unique"]) > 1, diagnostic
    for tag in ("JOINT", "IMU"):
        marker = re.search(
            rf"^\[PARITY {tag}\] equal=1 frames=(\d+) ticks_equal=1$", out, re.MULTILINE,
        )
        assert marker and int(marker.group(1)) >= 1, diagnostic
    raw = re.search(
        r"^\[PARITY RAW\] rgb_c_contiguous=[01] depth_c_contiguous=[01] "
        r"rgb_shape=480x640(?:x\d+)* depth_shape=480x640 rgb_dtype=\S+ depth_dtype=\S+$",
        out, re.MULTILINE,
    )
    assert raw is not None, diagnostic
    for marker in (
        "[PARITY CONTIG] rgb=1 depth=1",
        "[PARITY SHAPE] rgb=480x640x3 depth=480x640",
        "[PARITY COMPARE DONE]",
    ):
        assert marker in lines, diagnostic
    assert any(line.startswith("[PARITY CAMPARAMS] ") for line in lines), diagnostic
