"""USD-authored sensor delivery via the official APIs selected by #610."""

import json
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    path = tmp_path_factory.mktemp("sensors") / "rig.usda"
    runner = Path(__file__).with_name("_usd_sensor_runner.py")
    result = subprocess.run(
        ["/isaac-sim/python.sh", str(runner), str(path)],
        capture_output=True, text=True, timeout=900,
    )
    # Kit can exit zero on exception. Only a completed probe prints this marker.
    marker = "[USD SENSOR DATA] "
    lines = [line for line in result.stdout.splitlines() if line.startswith(marker)]
    assert result.returncode == 0 and len(lines) == 1, result.stdout + result.stderr
    return json.loads(lines[0][len(marker):])


def test_rgb_camera_sees_lit_floor(samples):
    frame = samples["camera"]
    assert frame["shape"] == [240, 320, 3]
    assert frame["max"] > 0


def test_depth_camera_measures_distance_to_floor(samples):
    frame = samples["depth_camera"]
    assert frame["shape"] == [240, 320]
    assert frame["center_m"] == pytest.approx(2.0, abs=0.05)


def test_depth_camera_uses_authored_render_product(samples):
    assert samples["depth_camera"]["product"] == "/World/Robot/Products/Depth"


def test_imu_delivers_valid_orientation(samples):
    assert samples["imu"]["orientation_norm"] == pytest.approx(1.0, abs=1e-3)


@pytest.mark.parametrize("kind", ["2d_lidar", "3d_lidar"])
def test_lidar_returns_finite_positive_ranges(samples, kind):
    assert samples[kind]["hits"] > 0


def test_returns_follow_the_authored_scan_planes(samples):
    assert samples["2d_lidar"]["elevations"] == [0]
    assert samples["3d_lidar"]["elevations"] == pytest.approx(range(-15, 16, 2), abs=0.1)
