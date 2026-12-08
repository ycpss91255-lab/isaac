import ast
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))

from isaac_devkit import output_python, sensor_dispatch
from isaac_devkit.output_hub import OutputHub

np = pytest.importorskip("numpy")
pytestmark = pytest.mark.core


@pytest.fixture
def rtx(monkeypatch, simulation_clock):
    module = ModuleType("isaacsim.sensors.experimental.rtx")
    module.parse_generic_model_output_data = lambda data: data
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return module


def _sensor(data, prim=None):
    def get_data(annotator):
        assert annotator == "generic-model-output"
        return data, {}

    return SimpleNamespace(get_data=get_data, lidar=SimpleNamespace(prims=[prim or _Prim()]))


@pytest.mark.parametrize("kind", ["lidar_2d", "lidar_3d"])
def test_lidar_callbacks_deliver_each_sample_once(rtx, kind):
    gmo = SimpleNamespace(timestampNs=0, x=[1], y=[2], z=[3])
    sources = [("lidar", kind, output_python._lidar_reader(_sensor(gmo), kind))]
    hub = OutputHub()
    frames = []
    hub.register(frames.append)

    hub.emit(1, sources)
    hub.emit(2, sources)
    assert len(frames) == 1
    gmo.timestampNs = 100_000_000
    hub.emit(3, sources)

    assert [f.kind for f in frames] == [kind, kind]


def test_empty_2d_scan_delivers_one_frame_per_timestamp(rtx):
    gmo = SimpleNamespace(timestampNs=200_000_000, x=[], y=[], z=[])
    sensor = _sensor(None)
    sources = [("scan", "lidar_2d", output_python._lidar_reader(sensor, "lidar_2d"))]
    hub = OutputHub()
    frames = []
    hub.register(frames.append)
    hub.emit(1, sources)
    assert not frames

    sensor.get_data = _sensor(gmo).get_data
    hub.emit(2, sources)
    hub.emit(3, sources)
    assert len(frames) == 1
    scan = frames[0].data
    np.testing.assert_array_equal(scan["ranges"], np.full(360, -1))
    np.testing.assert_allclose(scan["angles"], np.deg2rad(np.arange(-180, 180)), atol=1e-6)
    gmo.timestampNs += 200_000_000
    hub.emit(4, sources)
    assert len(frames) == 2


def test_lidar_3d_returns_cartesian_xyz_as_float32(rtx, monkeypatch):
    xyz = np.array([
        [3.8, -1.5, 0.25],
        [3.8, 2.0, -0.5],
        [3.8, 0.0, 0.0],
        [90.0, -45.0, 12.0],
    ], dtype=np.float64)
    expected = xyz.astype(np.float32)
    gmo = SimpleNamespace(timestampNs=0, x=xyz[:, 0], y=xyz[:, 1], z=xyz[:, 2])

    def unexpected_deg2rad(*args, **kwargs):
        pytest.fail("3D Cartesian coordinates must bypass angle conversion")

    monkeypatch.setattr(np, "deg2rad", unexpected_deg2rad)
    points = output_python._lidar_reader(_sensor(gmo), "lidar_3d")().data

    assert points.shape == (4, 3)
    assert points.dtype == np.float32
    np.testing.assert_array_equal(points, expected)


def test_lidar_3d_without_data_returns_none(rtx):
    assert output_python._lidar_reader(_sensor(None), "lidar_3d")() is None


def test_lidar_3d_omits_zero_range_returns(rtx):
    xyz = np.array([[0, 0, 0], [0, -2, 0], [0, 0, 0], [0, 0, 3]], dtype=np.float32)
    gmo = SimpleNamespace(timestampNs=0, x=xyz[:, 0], y=xyz[:, 1], z=xyz[:, 2])

    points = output_python._lidar_reader(_sensor(gmo), "lidar_3d")().data

    np.testing.assert_array_equal(points, [[0, -2, 0], [0, 0, 3]])


def test_lidar_2d_returns_ranges_and_angles_in_radians(rtx):
    gmo = SimpleNamespace(timestampNs=0, x=[-90, 0, 45], y=[1, 2, 3], z=[4.5, 2.0, 8.0])
    scan = output_python._lidar_reader(_sensor(gmo), "lidar_2d")().data

    assert scan["ranges"].dtype == scan["angles"].dtype == np.float32
    hits = scan["ranges"] >= 0
    np.testing.assert_array_equal(scan["ranges"][hits], gmo.z)
    np.testing.assert_allclose(scan["angles"][hits], [-np.pi / 2, 0, np.pi / 4])


class _Prim:
    def __init__(self):
        self.events = []

    def GetAttribute(self, name):
        values = {
            "omni:sensor:Core:scanType": "ROTARY",
            "omni:sensor:Core:scanRateBaseHz": 10,
            "omni:sensor:Core:patternFiringRateHz": 3600,
        }
        return SimpleNamespace(Get=lambda: values[name])

    def CreateAttribute(self, name, type_name, **kwargs):
        self.events.append(("CreateAttribute", name, type_name))

        def set_value(value):
            self.events.append(("Set", name, value))
            return True

        return SimpleNamespace(Set=set_value)


def test_make_sources_configures_only_3d_before_sensor_creation(rtx, monkeypatch):
    cloud = SimpleNamespace(name="cloud", prim="/World/CloudMount")
    scan = SimpleNamespace(name="scan", prim="/World/ScanMount")
    cloud_prim, scan_prim = _Prim(), _Prim()
    prims = {cloud.prim + "/Lidar": cloud_prim, scan.prim + "/Lidar": scan_prim}
    stage = SimpleNamespace(GetPrimAtPath=prims.__getitem__)
    stage_utils = SimpleNamespace(get_current_stage=lambda backend: stage)
    monkeypatch.setitem(sys.modules, "isaacsim.core.experimental.utils",
                        SimpleNamespace(stage=stage_utils))
    token_type = object()
    sdf = SimpleNamespace(ValueTypeNames=SimpleNamespace(Token=token_type))
    monkeypatch.setitem(sys.modules, "pxr", SimpleNamespace(Sdf=sdf))
    monkeypatch.setattr(sensor_dispatch, "enable_rtx_extension", lambda: None)
    monkeypatch.setattr(output_python, "_resolve_lidar_path",
                        lambda stage, path: path + "/Lidar")

    def lidar_sensor(path, annotators):
        prims[path].events.append(("LidarSensor",))
        return _sensor(None, prims[path])

    rtx.LidarSensor = lidar_sensor
    output_python.make_sources([], None, None, lidars_3d=[cloud], lidars_2d=[scan])

    before_sensor = cloud_prim.events[:cloud_prim.events.index(("LidarSensor",))]
    assert ("LidarSensor",) in scan_prim.events
    for name, value in (
        ("omni:sensor:Core:elementsCoordsType", "CARTESIAN"),
        ("omni:sensor:Core:outputFrameOfReference", "SENSOR"),
    ):
        assert [event for event in before_sensor if event[1] == name] == [
            ("CreateAttribute", name, token_type), ("Set", name, value),
        ]
        assert all(name not in event for event in scan_prim.events)


def test_output_python_has_no_spherical_to_cartesian_math():
    source = Path(output_python.__file__).read_text(encoding="utf-8")
    calls = (node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call))
    for call in calls:
        func = ast.unparse(call.func)
        assert func not in {"np.cos", "np.sin"}, ast.unparse(call)
        if func.split(".")[-1] == "deg2rad" and call.args:
            assert ast.unparse(call.args[0]) != "gmo.y", ast.unparse(call)
