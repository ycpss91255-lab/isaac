import subprocess
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.core

_PYTHON_SH = Path("/isaac-sim/python.sh")
_RUNNER = Path(__file__).with_name("_output_hub_geometry_runner.py")


@pytest.fixture(scope="module")
def wall_output(tmp_path_factory):
    if not _PYTHON_SH.exists():
        pytest.skip("needs the Isaac container")
    samples = tmp_path_factory.mktemp("wall") / "samples.npz"
    result = subprocess.run(
        [str(_PYTHON_SH), str(_RUNNER), "--repo-root", str(_RUNNER.resolve().parents[3]),
         "--samples", str(samples)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=900,
    )
    assert "[WALL EXIT CLEAN]" in result.stdout, result.stdout[-6000:]
    with np.load(samples) as data:
        return dict(data)


def test_lidar_3d_callback_matches_official_returns(wall_output):
    points = wall_output["points"]
    reference = wall_output["reference"]
    assert points.shape == reference.shape
    assert points.dtype == reference.dtype == np.float32
    assert len(points) >= 100
    np.testing.assert_array_equal(points, reference)


def test_lidar_3d_cloud_lands_on_offset_wall(wall_output):
    points = wall_output["points"]
    assert points.ndim == 2 and points.shape[1] == 3 and len(points) >= 100
    x, y, z = points.T
    assert np.median(x) == pytest.approx(8.0, abs=0.05)
    assert np.percentile(np.abs(x - 8.0), 95) <= 0.10
    assert 3.0 - 0.05 <= y.min() <= y.max() <= 5.0 + 0.05
    assert 1.0 - 0.05 <= z.min() <= z.max() <= 2.0 + 0.05


def test_planar_beams_measure_offset_wall(wall_output):
    ranges, angles = wall_output["ranges"], wall_output["angles"]
    forward = ranges[np.abs(angles) <= np.deg2rad(1.0)]
    assert len(forward) >= 1
    assert np.median(forward) == pytest.approx(8.0, abs=0.10)
    np.testing.assert_allclose(ranges * np.cos(angles), 8.0, atol=0.10, rtol=0)
    lateral = ranges * np.sin(angles)
    assert lateral.min() >= -0.25 - 0.10
    assert lateral.max() <= 1.75 + 0.10
    assert lateral.max() >= 1.75 - 0.15 - 0.10
