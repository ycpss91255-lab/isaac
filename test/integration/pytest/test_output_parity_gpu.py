"""Legacy and experimental Jetbot output parity across three Kit boots (#590)."""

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

# Across legacy DLSS boots (/rtx/post/aa/op reads back 3), mean absolute
# differences reached 0.048 and differing fractions reached 0.046. Scale each
# limit with the measured noise and allow for runs with unusually low noise.
RGB_NOISE_MULTIPLIER = 3.0
RGB_MIN_MEAN_LIMIT = 0.10
RGB_MIN_FRAC_LIMIT = 0.10

requires_isaac = pytest.mark.skipif(
    not Path(PYTHON_SH).exists(), reason="needs the Isaac container"
)


def rgb_within_noise_floor(
    noise_equal: int,
    candidate_equal: int,
    noise_mean: float,
    noise_frac: float,
    cand_mean: float,
    cand_frac: float,
) -> bool:
    """Check candidate RGB differences against this run's two legacy captures."""
    if noise_equal == 1:
        return candidate_equal == 1
    mean_limit = max(RGB_NOISE_MULTIPLIER * noise_mean, RGB_MIN_MEAN_LIMIT)
    frac_limit = max(RGB_NOISE_MULTIPLIER * noise_frac, RGB_MIN_FRAC_LIMIT)
    return cand_mean <= mean_limit and cand_frac <= frac_limit


@requires_isaac
def test_output_parity(tmp_path):
    robot_usd = fetch_test_asset("jetbot")
    for name, mode in (("legacy", "legacy"), ("legacy2", "legacy"), ("new", "new")):
        result = subprocess.run(
            [PYTHON_SH, str(RUNNER), "--mode", mode, "--repo-root", str(REPO_ROOT),
             "--robot-usd", str(robot_usd), "--out-dir", str(tmp_path / name)],
            capture_output=True, text=True, timeout=900,
        )
        diagnostic = f"{name}\n" + result.stdout[-3000:] + result.stderr[-2000:]
        assert "[PARITY RAISED]" not in result.stdout, diagnostic
        assert "[PARITY EXIT CLEAN]" in result.stdout.splitlines(), diagnostic
        assert "[PARITY AA] op=0" in result.stdout.splitlines(), diagnostic

    comparisons = {}
    for label, name in (("noise", "legacy2"), ("candidate", "new")):
        comparisons[label] = subprocess.run(
            [PYTHON_SH, str(RUNNER), "--mode", "compare",
             "--legacy-dir", str(tmp_path / "legacy"), "--new-dir", str(tmp_path / name)],
            capture_output=True, text=True, timeout=900,
        )
    diagnostic = "\n".join(
        f"{label} compare\n{result.stdout}{result.stderr[-2000:]}"
        for label, result in comparisons.items()
    )
    print(diagnostic)
    noise, candidate = comparisons["noise"], comparisons["candidate"]
    assert noise.returncode == candidate.returncode == 0, diagnostic
    out = candidate.stdout
    lines = out.splitlines()

    rgb_pattern = re.compile(
        r"^\[PARITY RGB\] equal=([01]) frames=(\d+) mismatched=\d+$", re.MULTILINE,
    )
    noise_rgb = rgb_pattern.search(noise.stdout)
    candidate_rgb = rgb_pattern.search(out)
    assert noise_rgb and int(noise_rgb.group(2)) >= 1, diagnostic
    assert candidate_rgb and int(candidate_rgb.group(2)) >= 1, diagnostic
    rgbdiff_pattern = re.compile(
        r"^\[PARITY RGBDIFF\] mean_abs_diff=(\d+\.\d{6}) "
        r"frac_differing=(\d+\.\d{6}) max_diff=\S+$", re.MULTILINE,
    )
    noise_diff = rgbdiff_pattern.search(noise.stdout)
    candidate_diff = rgbdiff_pattern.search(out)
    assert noise_diff and candidate_diff, diagnostic
    assert rgb_within_noise_floor(
        noise_equal=int(noise_rgb.group(1)),
        candidate_equal=int(candidate_rgb.group(1)),
        noise_mean=float(noise_diff.group(1)),
        noise_frac=float(noise_diff.group(2)),
        cand_mean=float(candidate_diff.group(1)),
        cand_frac=float(candidate_diff.group(2)),
    ), diagnostic

    depth = re.search(
        r"^\[PARITY DEPTH\] equal=1 frames=(\d+) mismatched=0$", out, re.MULTILINE,
    )
    assert depth and int(depth.group(1)) >= 1, diagnostic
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
        r"rgb_shape=480x640(?:x\d+)* depth_shape=480x640(?:x1)? "
        r"rgb_dtype=\S+ depth_dtype=\S+$",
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
