"""Hosted contracts for the experimental camera, joint and IMU readers (#590)."""

import ast
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")

_FRAMEWORK_DIR = Path(__file__).resolve().parents[3] / "framework"
sys.path.insert(0, str(_FRAMEWORK_DIR))

from isaac_devkit import output_python  # noqa: E402
from isaac_devkit.output import CameraOutput, ImuOutput, JointOutput  # noqa: E402
from isaac_devkit.output_hub import OutputHub  # noqa: E402

pytestmark = pytest.mark.core


@pytest.fixture
def experimental(monkeypatch):
    modules = {}
    for name in (
        "isaacsim", "isaacsim.sensors", "isaacsim.sensors.experimental",
        "isaacsim.sensors.experimental.rtx", "isaacsim.sensors.experimental.physics",
    ):
        module = modules[name] = ModuleType(name)
        monkeypatch.setitem(sys.modules, name, module)
        parent, _, child = name.rpartition(".")
        if parent:
            setattr(modules[parent], child, module)
    monkeypatch.setitem(sys.modules, "omni.replicator.core", None)
    api = modules["isaacsim.sensors.experimental"]
    for module, name in ((api.rtx, "CameraSensor"), (api.physics, "JointStateSensor"),
                         (api.physics, "IMUSensor")):
        sensor = Mock(spec_set=["get_data"])
        setattr(module, name, Mock(name=name, return_value=sensor))
    return api


def _check_warmup(sources):
    (_, _, read), = sources
    assert read() is None
    frames = []
    hub = OutputHub()
    hub.register(frames.append)
    hub.emit(0, sources)
    assert frames == []
    return hub, frames


@pytest.mark.parametrize("kind,annotator,channels,dtype", [
    ("rgb", "rgb", 3, np.uint8),
    ("depth", "distance_to_image_plane", 1, np.float32),
])
def test_camera_reader(experimental, kind, annotator, channels, dtype):
    cam = CameraOutput("front", "/Robot/FrontCamera", 640, 480, kind == "depth")
    ctor = experimental.rtx.CameraSensor
    get_data = ctor.return_value.get_data
    get_data.return_value = (None, {})
    sources = output_python.make_sources([cam], None, None)
    ctor.assert_called_once_with(cam.prim, resolution=(480, 640), annotators=[annotator])
    (name, source_kind, read), = sources
    assert (name, source_kind) == (cam.name, kind)
    hub, frames = _check_warmup(sources)

    shape = (cam.height, cam.width, channels)
    pixels = np.arange(np.prod(shape), dtype=dtype).reshape(shape)[:, ::-1, :]
    assert not pixels.flags.c_contiguous
    wp_array = Mock(spec_set=["numpy"])
    wp_array.numpy.return_value = pixels
    get_data.return_value = (wp_array, {})
    raw = read()
    assert isinstance(raw, np.ndarray) and raw.flags.c_contiguous
    np.testing.assert_array_equal(raw, pixels)
    hub.emit(1, sources)
    frame, = frames
    assert all(args == ((annotator,), {}) for args in get_data.call_args_list)
    assert frame.data.flags.c_contiguous
    np.testing.assert_array_equal(frame.data, pixels if kind == "rgb" else pixels[:, :, 0])


def test_joint_reader(experimental):
    joint = JointOutput("/Robot/Chassis")
    ctor = experimental.physics.JointStateSensor
    reading = {
        "dof_names": ("left", "right"), "positions": np.array([1, 2]),
        "velocities": np.array([3, 4]), "efforts": np.array([5, 6]), "is_valid": False,
    }
    ctor.return_value.get_data.return_value = reading
    sources = output_python.make_sources([], joint, None)
    ctor.assert_called_once_with(joint.prim)
    (name, kind, read), = sources
    assert (name, kind) == ("joint_state", "joint_state")
    hub, frames = _check_warmup(sources)

    reading["is_valid"] = True
    expected = {"names": ["left", "right"], "positions": [1, 2],
                "velocities": [3, 4], "efforts": [5, 6]}
    raw = read()
    assert raw.keys() == expected.keys()
    assert isinstance(raw["names"], list)
    for key, values in expected.items():
        np.testing.assert_array_equal(raw[key], values)
    hub.emit(1, sources)
    frame, = frames
    assert frame.data == expected
    ctor.return_value.get_data.assert_called_with()


def test_imu_reader(experimental):
    imu = ImuOutput("body_imu", "/Robot/Chassis/Imu")
    ctor = experimental.physics.IMUSensor
    reading = {
        "linear_acceleration": np.array([1, 2, 3]),
        "angular_velocity": np.array([4, 5, 6]),
        "orientation": np.array([0.5, -0.25, 0.75, -0.375]),
        "time": 1.5, "physics_step": 0,
    }
    ctor.return_value.get_data.return_value = reading
    sources = output_python.make_sources([], None, imu)
    ctor.assert_called_once_with(imu.prim)
    (name, kind, read), = sources
    assert (name, kind) == (imu.name, "imu")
    hub, frames = _check_warmup(sources)

    reading["physics_step"] = 1
    expected = {"lin_acc": [1, 2, 3], "ang_vel": [4, 5, 6],
                "orientation": [0.5, -0.25, 0.75, -0.375]}
    raw = read()
    assert raw.keys() == expected.keys()
    for key, values in expected.items():
        np.testing.assert_array_equal(raw[key], values)
    reading["physics_step"] = 2
    hub.emit(1, sources)
    frame, = frames
    assert frame.data == expected
    ctor.return_value.get_data.assert_called_with()


def test_imu_reader_skips_stale_frames(experimental):
    imu = ImuOutput("body_imu", "/Robot/Chassis/Imu")
    get_data = experimental.physics.IMUSensor.return_value.get_data
    get_data.side_effect = [
        {
            "linear_acceleration": np.array([step, step + 1, step + 2]),
            "angular_velocity": np.array([4, 5, 6]),
            "orientation": np.array([0.5, -0.25, 0.75, -0.375]),
            "time": step * 0.01,
            "physics_step": step,
        }
        for step in (0, 1, 1, 2, 2, 3)
    ]
    (_, _, read), = output_python.make_sources([], None, imu)

    results = [read() for _ in range(6)]
    assert [None if result is None else list(result["lin_acc"]) for result in results] == [
        None, [1, 2, 3], None, [2, 3, 4], None, [3, 4, 5],
    ]


@pytest.mark.parametrize("legacy_api", [
    "render_product", "AnnotatorRegistry", "get_sensor_reading",
])
def test_readers_have_no_legacy_api(legacy_api):
    # This guard is auxiliary. The GPU parity test verifies reader behaviour.
    tree = ast.parse(Path(output_python.__file__).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.alias):
            names.update(node.name.split("."))
            if node.asname is not None:
                names.add(node.asname)
    assert legacy_api not in names
