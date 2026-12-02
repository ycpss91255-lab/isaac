"""The USD integration probe reads lidar hits from the basic GMO fields."""

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytestmark = pytest.mark.core


def test_lidar_hits_without_scan_complete(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "integration/pytest"))
    from _usd_sensor_runner import read_sample

    # The last entry is outside numElements. Only the first ray hit the wall.
    scan = SimpleNamespace(
        scanComplete=0, numElements=4, elementsCoordsType="SPHERICAL",
        y=np.array([-15, -5, 5, 10, 15]), z=np.array([4.0, 0, np.inf, np.nan, 8.0]),
    )
    buffer = np.array([1], dtype=np.uint8)
    rtx = SimpleNamespace(parse_generic_model_output_data=lambda data: scan)
    monkeypatch.setitem(sys.modules, "isaacsim.sensors.experimental.rtx", rtx)
    sensor = SimpleNamespace(get_data=lambda annotator: (buffer, {}))

    assert read_sample("3d_lidar", sensor) == {"hits": 1, "elevations": [-15]}
