"""OutputHub GPU delivery test (isaac#365).

Boots a headless Isaac scene inside the devel-test GPU container with the
official Jetbot USD (``test/test_assets.py``), connects Python callbacks
to sensor outputs (RGB, depth, joint state, IMU and both lidars) through
``setup_output``, steps the app and asserts every registered callback fired
with the documented dtypes. Pass criterion is marker lines from
``_output_hub_runner.py`` (Kit's ``app.close`` swallows the exit code).

Run inside the GPU test container::

    ./script/run.sh -t test -- /isaac-sim/python.sh -m pytest \
        <repo>/test/integration/pytest/test_output_hub_gpu.py -s
"""

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

_TEST_DIR = Path(__file__).resolve().parents[2]
if str(_TEST_DIR) not in sys.path:
    sys.path.insert(0, str(_TEST_DIR))

from test_assets import fetch_test_asset  # noqa: E402
from _output_hub_runner import WARMUP_TIMEOUT_SEC  # noqa: E402

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER = Path(__file__).parent / "_output_hub_runner.py"
PYTHON_SH = "/isaac-sim/python.sh"
# Leave time for the physics-only and resumed-render checks, then Kit shutdown.
SUBPROC_TIMEOUT_SEC = WARMUP_TIMEOUT_SEC + 120

# Geometry thresholds for the USD-authored 3D lidar in the Jetbot scene.
MIN_CLOUD_POINTS = 1000
MIN_GROUND_POINTS = 200
MAX_GROUND_Z_ABS_M = 0.02
MAX_GROUND_Z_RMS_M = 0.01
MIN_RANGE_M = 0.1
MAX_RANGE_M = 100.0

requires_isaac = pytest.mark.skipif(
    not Path(PYTHON_SH).exists(), reason="needs the Isaac container"
)


@pytest.fixture(scope="module")
def runner_output(tmp_path_factory):
    robot_usd = fetch_test_asset("jetbot")
    scene_usd = tmp_path_factory.mktemp("hub") / "scene.usda"
    warmup_deadline = time.monotonic() + WARMUP_TIMEOUT_SEC
    result = subprocess.run(
        [PYTHON_SH, str(RUNNER), "--repo-root", str(REPO_ROOT),
         "--robot-usd", str(robot_usd), "--scene-usd", str(scene_usd),
         "--warmup-deadline", str(warmup_deadline)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, timeout=SUBPROC_TIMEOUT_SEC,
    )
    out = result.stdout
    print(out, end="")  # Preserve Kit output in pytest's capture and with -s.
    assert "[HUB RAISED]" not in out, out[-2000:]
    assert "[HUB EXIT CLEAN]" in out, out[-2000:]
    return out


@requires_isaac
def test_rgb_callback_delivers_uint8_hw3(runner_output):
    m = re.search(r"\[HUB RGB\] count=(\d+) dtype=(\S+) shape=(\S+)",
                  runner_output)
    assert m and int(m.group(1)) >= 1, runner_output[-1500:]
    assert m.group(2) == "uint8" and m.group(3) == "480x640x3"


@requires_isaac
def test_depth_callback_delivers_float32_hw(runner_output):
    m = re.search(r"\[HUB DEPTH\] count=(\d+) dtype=(\S+) shape=(\S+)",
                  runner_output)
    assert m and int(m.group(1)) >= 1, runner_output[-1500:]
    assert m.group(2) == "float32" and m.group(3) == "480x640"


@requires_isaac
def test_empty_depth_has_positive_infinity_without_zeros_or_nans(runner_output):
    marker = re.search(
        r"^\[HUB DEPTH_EMPTY\] count=(\d+) total=(\d+) finite=(\d+) "
        r"inf=(\d+) zero=(\d+) nan=(\d+)$",
        runner_output, re.MULTILINE,
    )
    assert marker, runner_output[-1500:]
    count, total, finite, inf, zero, nan = map(int, marker.groups())
    assert count > 0
    assert inf > 0
    assert zero == 0
    assert nan == 0
    assert inf + finite == total


@requires_isaac
def test_joint_state_callback_delivers_names(runner_output):
    m = re.search(r"\[HUB JOINT\] count=(\d+) names=(\d+)", runner_output)
    assert m and int(m.group(1)) >= 1 and int(m.group(2)) >= 1


@requires_isaac
def test_imu_callback_delivers_wxyz_orientation(runner_output):
    m = re.search(r"\[HUB IMU\] count=(\d+) orientation_len=(\d+)",
                  runner_output)
    assert m and int(m.group(1)) >= 1 and int(m.group(2)) == 4


@requires_isaac
def test_lidar_3d_callback_delivers_float32_points(runner_output):
    marker = re.search(
        r"^\[HUB LIDAR3D\] count=(\d+) dtype=float32 shape=(\d+)x3$",
        runner_output, re.MULTILINE,
    )
    assert marker, runner_output[-1500:]
    count, points = map(int, marker.groups())
    assert count >= 1 and points >= 1


@requires_isaac
def test_lidar_3d_points_match_ground_plane(runner_output):
    marker = re.search(
        r"^\[HUB LIDAR3D_GEOM\] points=(\d+) finite=(\d+) ground=(\d+) "
        r"ground_z_mean_abs=\S+ ground_z_max_abs=(\S+) ground_z_rms=(\S+) "
        r"range_min=(\S+) range_max=(\S+)$",
        runner_output, re.MULTILINE,
    )
    assert marker, runner_output[-2000:]
    geometry = marker.group(0)
    points, finite, ground = map(int, marker.group(1, 2, 3))
    max_abs, rms, range_min, range_max = map(float, marker.group(4, 5, 6, 7))
    assert finite == points, geometry
    assert points >= MIN_CLOUD_POINTS, geometry
    assert ground >= MIN_GROUND_POINTS, geometry
    assert max_abs < MAX_GROUND_Z_ABS_M, geometry
    assert rms < MAX_GROUND_Z_RMS_M, geometry
    assert MIN_RANGE_M < range_min, geometry
    assert range_max < MAX_RANGE_M, geometry


@requires_isaac
def test_lidar_2d_callback_delivers_paired_float32_vectors(runner_output):
    marker = re.search(
        r"^\[HUB LIDAR2D\] count=(\d+) dtype=float32 shape=(\d+) "
        r"angles_dtype=float32 angles_shape=(\d+)$",
        runner_output, re.MULTILINE,
    )
    assert marker, runner_output[-1500:]
    count, ranges, angles = map(int, marker.groups())
    assert count >= 1 and ranges == angles >= 1


@requires_isaac
def test_rtx_callbacks_pause_during_physics_only_steps(runner_output):
    marker = re.search(r"^\[HUB FRESHNESS\] (.+)$", runner_output, re.MULTILINE)
    assert marker, runner_output[-2000:]
    report = json.loads(marker.group(1))
    assert report["physics_steps"] == 8, report
    for kind in ("rgb", "depth", "lidar_3d", "lidar_2d"):
        assert report["rendered"][kind] > 0, report
        assert report["physics_only"][kind] == 0, report
        assert report["resumed"][kind] > 0, report
