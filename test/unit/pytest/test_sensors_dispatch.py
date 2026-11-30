"""Hosted checks for sensor config compatibility and USD prim creation."""

import math
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))
from isaac_devkit import sensor_prim, sensors as sensor_setup

pytestmark = pytest.mark.core


class TestBackwardCompatReexports:
    """The sensors module must still expose load_config, get_category,
    validate_camera for backward compatibility with scene.py and
    external callers."""

    def test_has_load_config(self):
        assert callable(sensor_setup.load_config)

    def test_has_get_category(self):
        assert callable(sensor_setup.get_category)

    def test_has_validate_camera(self):
        assert callable(sensor_setup.validate_camera)

    def test_has_setup_sensor(self):
        assert callable(sensor_setup.setup_sensor)

    def test_has_setup_sensors(self):
        assert callable(sensor_setup.setup_sensors)


class TestSetupSensorsStillRaises:
    """setup_sensors is a stub until #131."""

    def test_raises_not_implemented(self):
        with pytest.raises(NotImplementedError):
            sensor_setup.setup_sensors(None, None)


class TestLoadConfigRosOptionalViaBackcompat:
    """load_config accessed through the sensors module also accepts
    missing ros: section (the new optional behavior)."""

    def test_no_ros_section(self, tmp_path):
        cfg = {
            "mount": {
                "parent_prim": "/World/Robot/base_link",
                "pose": {"xyz": [0, 0, 0.1], "rpy": [0, 0, 0]},
            },
            "sensor": {"category": "imu", "type": "imu"},
        }
        path = tmp_path / "imu_no_ros.yaml"
        path.write_text(yaml.dump(cfg))
        loaded = sensor_setup.load_config(path)
        assert loaded["ros"] is None

    def test_with_ros_section(self, tmp_path):
        cfg = {
            "mount": {
                "parent_prim": "/World/Robot/base_link",
                "pose": {"xyz": [0, 0, 0.1], "rpy": [0, 0, 0]},
            },
            "sensor": {"category": "imu", "type": "imu"},
            "ros": {"topic_prefix": "/imu", "frame_id_prefix": "imu"},
        }
        path = tmp_path / "imu.yaml"
        path.write_text(yaml.dump(cfg))
        loaded = sensor_setup.load_config(path)
        assert loaded["ros"] is not None


class RecordingOptics:
    horizontal = None

    def set_focal_lengths(self, focal_lengths):
        self.focal = focal_lengths

    def set_apertures(self, horizontal_apertures=None, vertical_apertures=None):
        if horizontal_apertures is not None:
            self.horizontal = horizontal_apertures
        if vertical_apertures is not None:
            self.vertical = vertical_apertures

    def set_clipping_ranges(self, near_distances, far_distances):
        self.clipping = (near_distances, far_distances)


@pytest.fixture
def camera_scene(monkeypatch, stub_module):
    stage = Mock()
    stage.GetPrimAtPath.return_value.IsValid.return_value = True
    pxr = MagicMock()
    pxr.UsdGeom.GetStageMetersPerUnit.return_value = 1.0
    monkeypatch.setitem(sys.modules, "pxr", pxr)
    monkeypatch.setattr(sensor_prim, "set_xform_pose", Mock())
    enable = Mock()
    monkeypatch.setattr(sensor_setup, "_enable_extensions", enable)
    monkeypatch.setitem(sys.modules, "omni.graph.core", None)
    monkeypatch.setitem(sys.modules, "isaac_devkit.sensor_ros", None)

    optics, rates, resolutions = {}, {}, {}
    references = []

    class RtxCamera:
        def __init__(self, path, *, tick_rate=None, **kwargs):
            assert "resolution" not in kwargs, "CameraSensor owns the render resolution"
            self.paths = [path]
            self.camera = optics.setdefault(path, RecordingOptics())
            if tick_rate is not None:
                rates[path] = tick_rate

        @classmethod
        def create(cls, path, *, usd_path=None, tick_rate=None, **kwargs):
            if usd_path is not None:
                references.append((path, usd_path))
                # create() returns the first Camera descendant of the asset.
                path = f"{path}/RSD455/Camera_OmniVision_OV9782_Color"
            return cls(path, tick_rate=tick_rate, **kwargs)

    def camera_sensor(path, *, resolution, **kwargs):
        camera = RtxCamera(path) if isinstance(path, str) else path
        height, width = resolution
        resolutions[camera.paths[0]] = (height, width)
        # CameraSensor enforces square pixels on construction. Preserve this
        # side effect so it cannot silently overwrite the configured VFOV.
        if camera.camera.horizontal is not None:
            camera.camera.vertical = camera.camera.horizontal * height / width
        return SimpleNamespace(camera=camera.camera, resolution=resolution)

    rtx = stub_module("isaacsim.sensors.experimental.rtx")
    rtx.RtxCamera = RtxCamera
    rtx.CameraSensor = camera_sensor
    return SimpleNamespace(
        stage=stage, optics=optics, rates=rates, resolutions=resolutions,
        references=references, enable=enable,
    )


_CAMERA_CONFIG = Path(__file__).resolve().parents[3] / "src/config/camera"


@pytest.mark.parametrize("with_ros", [False, True])
def test_custom_camera_dispatch_applies_per_camera_settings(camera_scene, with_ros):
    cfg = sensor_setup.load_config(_CAMERA_CONFIG / "custom.yaml")
    if not with_ros:
        cfg["ros"] = None
    # Distinguish streams from each other and from common runtime defaults.
    color, depth = cfg["sensors"]
    depth.update(resolution=[848, 480], fps=15, hfov=78.0, vfov=49.0)
    prefix = cfg["ros"]["frame_id_prefix"] if with_ros else "custom"
    mount = f"{cfg['mount']['parent_prim']}/{prefix}_mount"

    assert sensor_setup.setup_sensor(cfg, camera_scene.stage) == mount
    paths = {f"{mount}/{entry['name']}" for entry in (color, depth)}
    assert camera_scene.optics.keys() == paths
    for entry in (color, depth):
        path = f"{mount}/{entry['name']}"
        assert camera_scene.rates[path] == entry["fps"]
        width, height = entry["resolution"]
        assert camera_scene.resolutions[path] == (height, width)
        optics = camera_scene.optics[path]
        assert optics.focal == pytest.approx(0.018)
        assert optics.horizontal == pytest.approx(0.036 * math.tan(math.radians(entry["hfov"]) / 2))
        assert optics.vertical == pytest.approx(0.036 * math.tan(math.radians(entry["vfov"]) / 2))

    assert camera_scene.optics[f"{mount}/{depth['name']}"].clipping == tuple(depth["range_m"])
    assert all("isaacsim.ros2.bridge" not in args for args, _ in camera_scene.enable.call_args_list)


def test_realsense_dispatch_creates_asset_and_configures_child_cameras(camera_scene, stub_module):
    cfg = sensor_setup.load_config(_CAMERA_CONFIG / "realsense.yaml")
    # Exercise dispatch independently of the shipped YAML path regression.
    cfg["sensor"]["asset_suffix"] = "Isaac/Sensors/RealSense/D455/rsd455.usd"
    cfg["sensor"]["depth_range_m"] = [0.35, 8.0]
    cfg["overrides"] = {
        "color": {"width": 960, "height": 540},
        "depth": {"width": 848, "height": 480},
    }
    stub_module("isaacsim.storage.native").get_assets_root_path = lambda: "/test-assets"
    mount = f"{cfg['mount']['parent_prim']}/RealSenseMount"

    assert sensor_setup.setup_sensor(cfg, camera_scene.stage) == mount
    assert camera_scene.references == [(mount, f"/test-assets/{cfg['sensor']['asset_suffix']}")]
    color = f"{mount}/RSD455/Camera_OmniVision_OV9782_Color"
    depth = f"{mount}/RSD455/Camera_Pseudo_Depth"
    assert camera_scene.resolutions[color] == (540, 960)
    assert camera_scene.resolutions[depth] == (480, 848)
    assert camera_scene.optics[depth].clipping == (0.35, 8.0)


def test_realsense_override_writes_vec2i_render_product_resolution(camera_scene, stub_module):
    from pxr import Gf, Usd, UsdRender

    class Vec2i:
        def __init__(self, width, height):
            assert type(width) is int and type(height) is int
            self.width = width
            self.height = height

    Gf.Vec2i = Vec2i
    cfg = sensor_setup.load_config(_CAMERA_CONFIG / "realsense.yaml")
    cfg["overrides"]["color"] = {"width": 960, "height": 540}
    stub_module("isaacsim.storage.native").get_assets_root_path = lambda: "/test-assets"
    mount = f"{cfg['mount']['parent_prim']}/RealSenseMount"
    product_prim = Mock()
    product_prim.IsA.side_effect = lambda schema: schema is UsdRender.Product
    Usd.PrimRange.return_value = [product_prim]
    product = UsdRender.Product.return_value
    product.GetCameraRel.return_value.GetTargets.return_value = [
        f"{mount}/RSD455/Camera_OmniVision_OV9782_Color"
    ]

    sensor_setup.setup_sensor(cfg, camera_scene.stage)

    write = product.GetResolutionAttr.return_value.Set
    write.assert_called_once()
    (value,) = write.call_args.args
    assert isinstance(value, Vec2i)
    assert (value.width, value.height) == (960, 540)


def test_imu_dispatch_creates_sensor_and_returns_authored_path(monkeypatch):
    config = Path(__file__).resolve().parents[3] / "src/config/imu/default.yaml"
    cfg = sensor_setup.load_config(config)
    cfg["sensor"]["filter"] = {"linear_acceleration": 3, "angular_velocity": 5, "orientation": 7}
    requested_path = f"{cfg['mount']['parent_prim']}/imu_mount/imu_sensor"
    created_path = f"{requested_path}_01"

    stage = Mock()
    parent = stage.GetPrimAtPath.return_value
    parent.IsValid.return_value = True
    parent.HasAPI.return_value = True
    monkeypatch.setitem(sys.modules, "pxr", Mock())
    monkeypatch.setattr(sensor_prim, "set_xform_pose", Mock())
    monkeypatch.setitem(sys.modules, "omni.kit.commands", None)

    extension = "isaacsim.sensors.experimental.physics"
    physics = Mock()
    physics.IMU.create = Mock(spec=lambda path, **kwargs: None, return_value=Mock(paths=[created_path]))
    monkeypatch.setitem(sys.modules, extension, None)
    enabled = []

    def enable_extensions(*names):
        enabled.extend(names)
        if extension in names:
            monkeypatch.setitem(sys.modules, extension, physics)

    monkeypatch.setattr(sensor_setup, "_enable_extensions", enable_extensions)
    result = sensor_setup.setup_sensor(cfg, stage)

    assert extension in enabled
    physics.IMU.create.assert_called_once_with(
        requested_path,
        linear_acceleration_filter_size=3,
        angular_velocity_filter_size=5,
        orientation_filter_size=7,
    )
    assert result == created_path
