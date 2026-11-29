"""Check both RTX lidar callbacks against a wall of known dimensions."""

import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_PYTHON_SH = Path("/isaac-sim/python.sh")
_RUNNER = Path(__file__).with_name("_output_hub_geometry_runner.py")


@pytest.fixture(scope="module")
def wall_output():
    if not _PYTHON_SH.exists():
        pytest.skip("needs the Isaac container")
    result = subprocess.run(
        [str(_PYTHON_SH), str(_RUNNER), "--repo-root", str(_RUNNER.resolve().parents[3])],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=900,
    )
    assert "[WALL EXIT CLEAN]" in result.stdout, result.stdout[-3000:]
    return result.stdout


def test_os1_cloud_lands_on_offset_wall(wall_output):
    marker = re.search(
        r"^\[WALL CLOUD\] n=(\d+) x=(\S+) y=(\S+) z=(\S+) p95_dx=(\S+)$",
        wall_output, re.MULTILINE,
    )
    assert marker, wall_output[-3000:]
    assert int(marker[1]) >= 100
    x, y, z, p95_dx = map(float, marker.groups()[1:])
    # Ouster OS1 Rev7 datasheet, Range Accuracy (1024 @ 10 Hz), gives
    # +/-2.5 cm mean error on diffuse targets. Allow twice that for the
    # median and four times that for the 95th percentile of individual hits.
    # https://data.ouster.io/downloads/datasheets/datasheet-rev7-v3p2-os1.pdf
    assert x == pytest.approx(8.0, abs=0.05)
    assert p95_dx <= 0.10
    # The off-center face has disjoint Y and Z extents in the sensor frame.
    assert 3.0 - 0.05 <= y <= 5.0 + 0.05
    assert 1.0 - 0.05 <= z <= 2.0 + 0.05


def test_planar_forward_beams_measure_wall_distance(wall_output):
    marker = re.search(r"^\[WALL SCAN\] n=(\d+) median_range=(\S+)$",
                       wall_output, re.MULTILINE)
    assert marker, wall_output[-3000:]
    assert int(marker[1]) >= 5
    # At 8 m, a 1-degree beam adds <2 mm of slant range. Allow 10 cm for
    # the median, five times the RTX schema's default rangeAccuracyM (2 cm).
    # https://docs.omniverse.nvidia.com/kit/docs/omni.usd.schema.omni_sensors/110.1.5/omni_sensors_schema.html#omnisensorgenericlidarcoreapi
    assert float(marker[2]) == pytest.approx(8.0, abs=0.10)
