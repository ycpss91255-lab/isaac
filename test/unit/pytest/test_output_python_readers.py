"""Hosted contracts for the experimental camera, joint and IMU readers (#590)."""

import ast
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, call

import pytest

np = pytest.importorskip("numpy")

_FRAMEWORK_DIR = Path(__file__).resolve().parents[3] / "framework"
sys.path.insert(0, str(_FRAMEWORK_DIR))

from isaac_devkit import output_python  # noqa: E402
from isaac_devkit.output import CameraOutput, ImuOutput, JointOutput, setup_output  # noqa: E402
from isaac_devkit.output_hub import OutputHub  # noqa: E402

pytestmark = pytest.mark.core


def test_render_clock_workaround_has_removal_instructions():
    marker = "臨時修補：待 IsaacSim#960 官方 API"
    assert marker in output_python.__doc__
    source = Path(output_python.__file__).read_text(encoding="utf-8")
    before_lags, assignment, _ = source.partition("\n_CAMERA_LAG_STEPS =")
    assert assignment
    header = before_lags.rsplit("\n\n", 1)[-1]
    assert header.startswith(f"# {marker}")
    assert "https://github.com/isaac-sim/IsaacSim/issues/960" in header
    assert "逐影格／逐掃描的代表時間或步號" in header
    assert "刪除延遲常數與 _render_clock" in header
    assert "改讀官方值" in header


@pytest.fixture
def experimental(monkeypatch, simulation_clock):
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
    replicator = ModuleType("omni.replicator.core")
    replicator.annotators = Mock(spec_set=["get"])
    frame_clock = Mock(spec_set=["attach", "get_data"])
    replicator.annotators.get.side_effect = {"rpFabricTime": frame_clock}.__getitem__
    frame_clock.get_data.return_value = {
        "fabricFrameTimeNumerator": 0, "fabricFrameTimeDenominator": 60,
    }
    monkeypatch.setitem(sys.modules, replicator.__name__, replicator)
    modules["isaacsim.sensors.experimental"].frame_clock = frame_clock
    api = modules["isaacsim.sensors.experimental"]
    for module, name in ((api.rtx, "CameraSensor"), (api.physics, "JointStateSensor"),
                         (api.physics, "IMUSensor")):
        sensor = Mock(spec_set=["get_data", "render_product"] if name == "CameraSensor"
                      else ["get_data"])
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


def test_callback_preserves_each_physics_readings_own_clock(experimental):
    experimental.physics.IMUSensor.return_value.get_data.return_value = {
        "linear_acceleration": [0, 0, 1], "angular_velocity": [0, 0, 0],
        "orientation": [1, 0, 0, 0], "time": 1.25, "physics_step": 75.0,
    }
    experimental.physics.JointStateSensor.return_value.get_data.return_value = {
        "dof_names": [], "positions": [], "velocities": [], "efforts": [],
        "is_valid": True, "time": 1.5, "physics_step": 90,
    }
    out = setup_output(joint=JointOutput("/robot"), imu=ImuOutput("imu", "/robot/imu"))
    frames = {}
    out.register(lambda frame: frames.update({frame.kind: frame}))
    out.step(999.0)

    for kind, expected in (("imu", (1.25, 75)), ("joint_state", (1.5, 90))):
        frame = frames[kind]
        assert frame.stamp == expected[0]
        assert frame.physics_step == expected[1]
        assert type(frame.stamp) is float and type(frame.physics_step) is int
        assert frame.stamp_estimated is False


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
    raw = read().data
    assert isinstance(raw, np.ndarray) and raw.flags.c_contiguous
    np.testing.assert_array_equal(raw, pixels)
    experimental.frame_clock.get_data.return_value["fabricFrameTimeNumerator"] = 1
    hub.emit(1, sources)
    frame, = frames
    assert all(args == ((annotator,), {}) for args in get_data.call_args_list)
    assert frame.data.flags.c_contiguous
    np.testing.assert_array_equal(frame.data, pixels if kind == "rgb" else pixels[:, :, 0])


@pytest.mark.parametrize("depth", [False, True], ids=["rgb", "depth"])
@pytest.mark.parametrize(("dt", "expected_stamp"), [(1 / 60, 2.0 - 2 / 60), (0.02, 1.96)])
def test_camera_stamp_estimates_rendered_step(experimental, simulation_clock, depth, dt, expected_stamp):
    pixels = np.zeros((1, 1, 1 if depth else 3))
    experimental.rtx.CameraSensor.return_value.get_data.return_value = (
        SimpleNamespace(numpy=lambda: pixels), {},
    )
    out = setup_output(cameras=[CameraOutput("front", "/cam", 1, 1, depth)])
    frames = []
    out.register(frames.append)
    simulation_clock.get_simulation_time = lambda: 2.0
    simulation_clock.get_physics_dt = lambda: dt
    out.step(999.0)
    (frame,) = frames
    assert type(frame.stamp) is float
    assert frame.stamp == pytest.approx(expected_stamp)
    assert type(frame.physics_step) is int and frame.physics_step == 58
    assert frame.stamp_estimated is True

    experimental.frame_clock.get_data.return_value["fabricFrameTimeNumerator"] = 1
    simulation_clock.get_simulation_time = lambda: dt
    simulation_clock.get_num_physics_steps = lambda: 1
    out.step()
    assert (frames[-1].stamp, frames[-1].physics_step) == (0.0, 0)


def test_camera_callbacks_deliver_each_render_once(experimental):
    cameras = [
        CameraOutput("color", "/Robot/Camera", 2, 2, False),
        CameraOutput("range", "/Robot/Camera", 2, 2, True),
    ]
    frame_clock = experimental.frame_clock.get_data.return_value
    pixels = Mock(spec_set=["numpy"])
    pixels.numpy.return_value = np.zeros((2, 2, 3), dtype=np.uint8)
    depth = Mock(spec_set=["numpy"])
    depth.numpy.return_value = np.ones((2, 2, 1), dtype=np.float32)
    readings = {"rgb": (pixels, {}), "distance_to_image_plane": (None, {})}
    experimental.rtx.CameraSensor.return_value.get_data.side_effect = readings.__getitem__
    sources = output_python.make_sources(cameras, None, None)
    frames = []
    hub = OutputHub()
    hub.register(frames.append)

    hub.emit(1, sources)
    readings["distance_to_image_plane"] = (depth, {})
    hub.emit(2, sources)
    frame_clock["fabricFrameTimeDenominator"] = 120
    hub.emit(3, sources)
    assert [f.name for f in frames] == ["color", "range"]
    frame_clock["fabricFrameTimeNumerator"] = 1
    hub.emit(4, sources)

    assert [f.name for f in frames] == ["color", "range", "color", "range"]


def test_cameras_share_one_sensor_per_prim_and_resolution(experimental):
    cameras = [
        CameraOutput("front_rgb", "/Robot/Cam", 640, 480, False),
        CameraOutput("front_depth", "/Robot/Cam", 640, 480, True),
    ]
    rgb = np.full((480, 640, 3), 42, dtype=np.uint8)
    depth = np.full((480, 640, 1), 1.5, dtype=np.float32)
    rgb_data = Mock(spec_set=["numpy"])
    rgb_data.numpy.return_value = rgb
    depth_data = Mock(spec_set=["numpy"])
    depth_data.numpy.return_value = depth
    readings = {
        "rgb": (rgb_data, {}),
        "distance_to_image_plane": (depth_data, {}),
    }
    ctor = experimental.rtx.CameraSensor
    get_data = ctor.return_value.get_data
    get_data.side_effect = readings.__getitem__

    sources = output_python.make_sources(cameras, None, None)

    ctor.assert_called_once_with(
        "/Robot/Cam", resolution=(480, 640), annotators=["rgb", "distance_to_image_plane"],
    )
    assert [(name, kind) for name, kind, _ in sources] == [
        ("front_rgb", "rgb"), ("front_depth", "depth"),
    ]
    (_, _, read_rgb), (_, _, read_depth) = sources
    np.testing.assert_array_equal(read_rgb().data, rgb)
    np.testing.assert_array_equal(read_depth().data, depth)
    assert get_data.call_args_list == [call("rgb"), call("distance_to_image_plane")]


def test_cameras_with_different_resolution_use_separate_sensors(experimental):
    cameras = [
        CameraOutput("front_rgb", "/Robot/Cam", 640, 480, False),
        CameraOutput("front_depth", "/Robot/Cam", 320, 240, True),
    ]
    ctor = experimental.rtx.CameraSensor
    rgb_sensor = Mock(spec_set=["get_data", "render_product"])
    depth_sensor = Mock(spec_set=["get_data", "render_product"])
    ctor.side_effect = [rgb_sensor, depth_sensor]
    rgb_sensor.get_data.return_value = (None, {})
    depth_sensor.get_data.return_value = (None, {})

    sources = output_python.make_sources(cameras, None, None)

    assert ctor.call_args_list == [
        call("/Robot/Cam", resolution=(480, 640), annotators=["rgb"]),
        call("/Robot/Cam", resolution=(240, 320), annotators=["distance_to_image_plane"]),
    ]
    (_, _, read_rgb), (_, _, read_depth) = sources
    assert read_rgb() is None
    rgb_sensor.get_data.assert_called_once_with("rgb")
    depth_sensor.get_data.assert_not_called()
    assert read_depth() is None
    depth_sensor.get_data.assert_called_once_with("distance_to_image_plane")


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
    reading.update(time=0.5, physics_step=30)
    expected = {"names": ["left", "right"], "positions": [1, 2],
                "velocities": [3, 4], "efforts": [5, 6]}
    raw = read().data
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
    raw = read().data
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
    assert [None if result is None else list(result.data["lin_acc"]) for result in results] == [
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
            # The camera exposes its own render_product; creating one here is legacy.
            if node.attr != "render_product" or getattr(node.value, "attr", None) == "create":
                names.add(node.attr)
        elif isinstance(node, ast.alias):
            names.update(node.name.split("."))
            if node.asname is not None:
                names.add(node.asname)
    assert legacy_api not in names
