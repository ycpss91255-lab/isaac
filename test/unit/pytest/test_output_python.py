"""Hosted tests for the RTX lidar readers and source registration (isaac#578)."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))

from isaac_devkit import output_python, sensors  # noqa: E402
from isaac_devkit.output import Lidar2dOutput, Lidar3dOutput  # noqa: E402

pytestmark = pytest.mark.core

_RTX = "isaacsim.sensors.experimental.rtx"
_ANNOTATOR = "generic-model-output"


@pytest.fixture
def rtx(monkeypatch):
    module = SimpleNamespace(
        LidarSensor=Mock(),
        parse_generic_model_output_data=Mock(),
    )
    monkeypatch.setitem(sys.modules, _RTX, module)
    return module


def _sensor(data):
    sensor = Mock()
    sensor.get_data.return_value = (data, {})
    return sensor


def test_lidar_reader_converts_oblique_rays_to_xyz(rtx):
    sensor = _sensor(b"cloud")
    rtx.parse_generic_model_output_data.return_value = SimpleNamespace(
        x=[30, -90], y=[-30, 0], z=[4, 2]
    )
    points = output_python._lidar_reader(sensor, "lidar_3d")()
    # The first ray has horizontal length 2*sqrt(3) and points down.
    np.testing.assert_allclose(points, [[3, np.sqrt(3), -2], [0, -2, 0]], atol=1e-6)
    sensor.get_data.assert_called_once_with(_ANNOTATOR)
    rtx.parse_generic_model_output_data.assert_called_once_with(b"cloud")


def test_lidar_reader_pairs_ranges_with_signed_radians(rtx):
    rtx.parse_generic_model_output_data.return_value = SimpleNamespace(
        x=[-90, 30], y=[0, 0], z=[7, 2.5]
    )
    scan = output_python._lidar_reader(_sensor(b"scan"), "lidar_2d")()
    np.testing.assert_array_equal(scan["ranges"], [7, 2.5])
    np.testing.assert_allclose(scan["angles"], [-np.pi / 2, np.pi / 6])


@pytest.mark.parametrize("kind", ["lidar_3d", "lidar_2d"])
def test_lidar_reader_skips_missing_data(rtx, kind):
    assert output_python._lidar_reader(_sensor(None), kind)() is None
    rtx.parse_generic_model_output_data.assert_not_called()


@pytest.fixture
def stage(monkeypatch):
    prims = {}
    for path, type_name in (
        ("/Roof", "Xform"), ("/Roof/Model", "Xform"),
        ("/Roof/Model/Lidar", "OmniLidar"), ("/Bumper", "OmniLidar"),
        ("/Empty", "Xform"),
    ):
        prim = Mock()
        prim.GetPath.return_value = path
        prim.GetTypeName.return_value = type_name
        prim.IsValid.return_value = True
        prims[path] = prim

    def prim_range(root):
        path = root.GetPath()
        return [prim for key, prim in prims.items()
                if key == path or key.startswith(path + "/")]

    usd = SimpleNamespace(PrimRange=prim_range)
    monkeypatch.setitem(sys.modules, "pxr", SimpleNamespace(Usd=usd))
    invalid = Mock()
    invalid.IsValid.return_value = False
    return SimpleNamespace(GetPrimAtPath=lambda path: prims.get(path, invalid))


def test_resolve_lidar_path_finds_nested_prim(stage):
    assert output_python._resolve_lidar_path(stage, "/Roof") == "/Roof/Model/Lidar"


@pytest.mark.parametrize("path", ["/Empty", "/Missing"])
def test_resolve_lidar_path_reports_missing_lidar(stage, path):
    with pytest.raises(ValueError, match=path):
        output_python._resolve_lidar_path(stage, path)


def test_make_sources_registers_readers_on_resolved_lidars(monkeypatch, stage, rtx):
    stage_utils = SimpleNamespace(get_current_stage=Mock(return_value=stage))
    monkeypatch.setitem(sys.modules, "isaacsim.core.experimental.utils",
                        SimpleNamespace(stage=stage_utils))
    enable = Mock()
    monkeypatch.setattr(sensors, "_enable_extensions", enable)

    def lidar_sensor(path, *, annotators):
        assert annotators == [_ANNOTATOR]
        return _sensor(path)

    rtx.LidarSensor.side_effect = lidar_sensor
    readings = {
        "/Roof/Model/Lidar": SimpleNamespace(x=[0], y=[0], z=[3]),
        "/Bumper": SimpleNamespace(x=[90], y=[0], z=[5]),
    }
    rtx.parse_generic_model_output_data.side_effect = readings.__getitem__

    sources = output_python.make_sources(
        (), None, None, lidars_3d=[Lidar3dOutput("roof", "/Roof")],
        lidars_2d=[Lidar2dOutput("bumper", "/Bumper")],
    )
    readers = {(name, kind): read for name, kind, read in sources}
    assert len(sources) == 2
    np.testing.assert_array_equal(readers["roof", "lidar_3d"](), [[3, 0, 0]])
    scan = readers["bumper", "lidar_2d"]()
    np.testing.assert_array_equal(scan["ranges"], [5])
    np.testing.assert_allclose(scan["angles"], [np.pi / 2])
    enable.assert_called_once_with(_RTX)
    stage_utils.get_current_stage.assert_called_once_with(backend="usd")
