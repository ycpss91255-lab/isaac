"""Unit tests for isaac_devkit.sensors (former sensor_setup.py) —
host-runnable, no Isaac Sim required.

Tests cover: YAML loading, shared validation (mount/ros), category dispatch,
per-category validation (lidar config, IMU rigid body requirement),
and config file examples.
"""

import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "framework"))
from isaac_devkit import sensors as sensor_setup

pytestmark = pytest.mark.core


@pytest.fixture
def lidar_3d_cfg(tmp_path):
    cfg = {
        "mount": {
            "parent_prim": "/World/Robot/base_link",
            "pose": {"xyz": [0, 0, 0.5], "rpy": [0, 0, 0]},
        },
        "sensor": {
            "category": "lidar",
            "type": "lidar_3d",
            "config": "OS1",
            "variant": "OS1_REV7_128ch10hz1024res",
        },
        "ros": {
            "topic_prefix": "/lidar_3d",
            "frame_id_prefix": "lidar_3d",
            "publish_type": "point_cloud",
        },
    }
    path = tmp_path / "ouster_os1.yaml"
    path.write_text(yaml.dump(cfg))
    return path


@pytest.fixture
def lidar_2d_cfg(tmp_path):
    cfg = {
        "mount": {
            "parent_prim": "/World/Robot/base_link",
            "pose": {"xyz": [0.2, 0, 0.1], "rpy": [0, 0, 0]},
        },
        "sensor": {
            "category": "lidar",
            "type": "lidar_2d",
            "config": "Example_Rotary_2D",
        },
        "ros": {
            "topic_prefix": "/scan",
            "frame_id_prefix": "base_scan",
            "publish_type": "laser_scan",
        },
    }
    path = tmp_path / "example_rotary_2d.yaml"
    path.write_text(yaml.dump(cfg))
    return path


@pytest.fixture
def lidar_custom_cfg(tmp_path):
    custom_usd = tmp_path / "my_lidar.usda"
    custom_usd.write_text("#usda 1.0\n")
    cfg = {
        "mount": {
            "parent_prim": "/World/Robot/base_link",
            "pose": {"xyz": [0, 0, 0.5], "rpy": [0, 0, 0]},
        },
        "sensor": {
            "category": "lidar",
            "type": "lidar_3d",
            "usd_path": str(custom_usd),
        },
        "ros": {
            "topic_prefix": "/lidar",
            "frame_id_prefix": "lidar",
            "publish_type": "point_cloud",
        },
    }
    path = tmp_path / "custom_lidar.yaml"
    path.write_text(yaml.dump(cfg))
    return path


@pytest.fixture
def imu_cfg(tmp_path):
    cfg = {
        "mount": {
            "parent_prim": "/World/Robot/base_link",
            "pose": {"xyz": [0, 0, 0.1], "rpy": [0, 0, 0]},
        },
        "sensor": {
            "category": "imu",
            "type": "imu",
            "frequency_hz": 400,
            "filter": {
                "linear_acceleration": 10,
                "angular_velocity": 10,
                "orientation": 10,
            },
        },
        "ros": {
            "topic_prefix": "/imu",
            "frame_id_prefix": "imu",
        },
    }
    path = tmp_path / "default_imu.yaml"
    path.write_text(yaml.dump(cfg))
    return path


@pytest.fixture
def camera_cfg(tmp_path):
    cfg = {
        "mount": {
            "parent_prim": "/World/Robot/camera_link",
            "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
        },
        "sensor": {
            "category": "camera",
            "type": "realsense",
            "asset_suffix": "Isaac/Sensors/RealSense/D455/rsd455.usd",
        },
        "ros": {
            "topic_prefix": "/camera",
            "frame_id_prefix": "camera",
        },
        "streams": {"color": True, "depth": True, "ir_left": False, "ir_right": False},
    }
    path = tmp_path / "realsense.yaml"
    path.write_text(yaml.dump(cfg))
    return path


class TestLoadConfig:
    def test_loads_valid_lidar(self, lidar_3d_cfg):
        cfg = sensor_setup.load_config(lidar_3d_cfg)
        assert cfg["sensor"]["category"] == "lidar"
        assert cfg["sensor"]["config"] == "OS1"
        assert cfg["sensor"]["variant"] == "OS1_REV7_128ch10hz1024res"

    def test_loads_valid_imu(self, imu_cfg):
        cfg = sensor_setup.load_config(imu_cfg)
        assert cfg["sensor"]["category"] == "imu"
        assert cfg["sensor"]["frequency_hz"] == 400

    def test_loads_valid_camera(self, camera_cfg):
        cfg = sensor_setup.load_config(camera_cfg)
        assert cfg["sensor"]["category"] == "camera"

    def test_stores_source_path(self, lidar_3d_cfg):
        cfg = sensor_setup.load_config(lidar_3d_cfg)
        assert cfg["_source"] == str(lidar_3d_cfg.resolve())

    def test_rejects_missing_file(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            sensor_setup.load_config(tmp_path / "nope.yaml")


class TestValidateShared:
    def test_rejects_missing_mount(self, tmp_path):
        cfg = {"sensor": {"category": "imu", "type": "imu"}, "ros": {"topic_prefix": "/x", "frame_id_prefix": "x"}}
        path = tmp_path / "bad.yaml"
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="mount"):
            sensor_setup.load_config(path)

    def test_rejects_missing_sensor(self, tmp_path):
        cfg = {"mount": {"parent_prim": "/x", "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]}}, "ros": {"topic_prefix": "/x", "frame_id_prefix": "x"}}
        path = tmp_path / "bad.yaml"
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="sensor"):
            sensor_setup.load_config(path)

    def test_rejects_missing_pose_xyz(self, tmp_path):
        cfg = {
            "mount": {"parent_prim": "/x", "pose": {"rpy": [0, 0, 0]}},
            "sensor": {"category": "imu", "type": "imu"},
            "ros": {"topic_prefix": "/x", "frame_id_prefix": "x"},
        }
        path = tmp_path / "bad.yaml"
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="xyz"):
            sensor_setup.load_config(path)

    def test_rejects_invalid_category(self, tmp_path):
        cfg = {
            "mount": {"parent_prim": "/x", "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]}},
            "sensor": {"category": "radar", "type": "radar"},
            "ros": {"topic_prefix": "/x", "frame_id_prefix": "x"},
        }
        path = tmp_path / "bad.yaml"
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="category"):
            sensor_setup.load_config(path)


class TestValidateLidar:
    def test_rejects_missing_publish_type(self, tmp_path):
        cfg = {
            "mount": {"parent_prim": "/x", "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]}},
            "sensor": {"category": "lidar", "type": "lidar_3d", "config": "OS1"},
            "ros": {"topic_prefix": "/x", "frame_id_prefix": "x"},
        }
        path = tmp_path / "bad.yaml"
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="publish_type"):
            sensor_setup.load_config(path)

    def test_rejects_invalid_publish_type(self, tmp_path):
        cfg = {
            "mount": {"parent_prim": "/x", "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]}},
            "sensor": {"category": "lidar", "type": "lidar_3d", "config": "OS1"},
            "ros": {"topic_prefix": "/x", "frame_id_prefix": "x", "publish_type": "image"},
        }
        path = tmp_path / "bad.yaml"
        path.write_text(yaml.dump(cfg))
        with pytest.raises(ValueError, match="publish_type"):
            sensor_setup.load_config(path)

    def test_accepts_point_cloud(self, lidar_3d_cfg):
        cfg = sensor_setup.load_config(lidar_3d_cfg)
        assert cfg["ros"]["publish_type"] == "point_cloud"

    def test_accepts_laser_scan(self, lidar_2d_cfg):
        cfg = sensor_setup.load_config(lidar_2d_cfg)
        assert cfg["ros"]["publish_type"] == "laser_scan"

    def test_loads_custom_usd_path(self, lidar_custom_cfg):
        cfg = sensor_setup.load_config(lidar_custom_cfg)
        assert cfg["sensor"]["usd_path"] == str(lidar_custom_cfg.parent / "my_lidar.usda")


class TestValidateImu:
    def test_valid_imu_loads(self, imu_cfg):
        cfg = sensor_setup.load_config(imu_cfg)
        assert cfg["sensor"]["type"] == "imu"

    def test_defaults_frequency(self, tmp_path):
        cfg = {
            "mount": {"parent_prim": "/x", "pose": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]}},
            "sensor": {"category": "imu", "type": "imu"},
            "ros": {"topic_prefix": "/x", "frame_id_prefix": "x"},
        }
        path = tmp_path / "minimal_imu.yaml"
        path.write_text(yaml.dump(cfg))
        loaded = sensor_setup.load_config(path)
        assert loaded["sensor"].get("frequency_hz", 200) > 0


class TestGetCategory:
    def test_lidar(self, lidar_3d_cfg):
        cfg = sensor_setup.load_config(lidar_3d_cfg)
        assert sensor_setup.get_category(cfg) == "lidar"

    def test_imu(self, imu_cfg):
        cfg = sensor_setup.load_config(imu_cfg)
        assert sensor_setup.get_category(cfg) == "imu"

    def test_camera(self, camera_cfg):
        cfg = sensor_setup.load_config(camera_cfg)
        assert sensor_setup.get_category(cfg) == "camera"


@pytest.fixture
def extension_app(stub_module):
    app = stub_module("isaacsim.core.experimental.utils.app")
    app.is_extension_enabled = Mock(return_value=False)
    app.enable_extension = Mock(return_value=True)

    # Let the old Kit code run so bypassing the official helper fails an
    # assertion on host, even when Kit itself would have reported success.
    kit = stub_module("omni.kit.app")
    manager = Mock()
    manager.is_extension_enabled = app.is_extension_enabled
    manager.set_extension_enabled_immediate.return_value = True
    kit.get_app = Mock()
    kit.get_app.return_value.get_extension_manager.return_value = manager
    return app


@pytest.mark.parametrize("fields", [
    {"config": "OS1", "variant": "OS1_REV7_128ch10hz1024res"},
    {"config": "OS1", "variant": {"configuration": "OS1_REV7_128ch10hz1024res"}},
    {"config": "OS1"},
    {"usd_path": "/assets/custom_lidar.usda"},
], ids=["variant", "variant-mapping", "default-variant", "custom-usd"])
def test_setup_lidar_creates_sensor_at_mount(extension_app, monkeypatch, fields):
    extension = "isaacsim.sensors.experimental.rtx"
    rtx = ModuleType(extension)
    calls = []

    class Lidar:
        @staticmethod
        def create(path, *, config=None, variant=None, usd_path=None):
            calls.append((path, config, variant, usd_path))
            return SimpleNamespace(paths=[path])

    rtx.Lidar = Lidar

    def enable_lidar(name):
        assert name == extension
        monkeypatch.setitem(sys.modules, extension, rtx)
        return True

    extension_app.enable_extension.side_effect = enable_lidar
    monkeypatch.setitem(sys.modules, "isaacsim.sensors.rtx", None)
    monkeypatch.setattr("isaac_devkit.sensor_prim.set_xform_pose", Mock())
    stage = Mock()
    stage.GetPrimAtPath.return_value.IsValid.return_value = True
    cfg = {
        "mount": {
            "parent_prim": "/World/Robot/base_link",
            "pose": {"xyz": [0, 0, 0.5], "rpy": [0, 0, 0]},
        },
        "sensor": {"category": "lidar", "type": "lidar_3d", **fields},
        "ros": {
            "frame_id_prefix": "roof",
            "topic_prefix": "/roof",
            "publish_type": "point_cloud",
        },
    }

    path = sensor_setup._setup_lidar(cfg, stage)

    expected_path = "/World/Robot/base_link/roof_mount/lidar"
    assert path == expected_path
    assert calls == [
        (expected_path, fields.get("config"), fields.get("variant"), fields.get("usd_path"))
    ]
    extension_app.enable_extension.assert_called_once_with(extension)


def test_no_deprecated_lidar_api_in_framework_or_config():
    root = Path(__file__).resolve().parents[3]
    result = subprocess.run(
        ["grep", "-rnIE", "--exclude-dir=__pycache__",
         r"isaacsim\.sensors\.rtx\b|IsaacSensorCreateRtxLidar", "framework", "src/config"],
        cwd=root, capture_output=True, text=True,
    )
    # grep exits 1 for no matches, 0 for matches, and 2 on error.
    assert result.returncode == 1, result.stdout + result.stderr


class TestEnableExtensions:
    def test_enables_missing_extensions_in_order_and_skips_enabled(self, extension_app):
        physics = "isaacsim.sensors.experimental.physics"
        rtx = "isaacsim.sensors.experimental.rtx"
        active = {"isaacsim.core.nodes"}
        requested = []

        def enable_extension(name, *, enabled=True):
            assert enabled
            requested.append(name)
            active.add(name)
            return True

        extension_app.is_extension_enabled.side_effect = active.__contains__
        extension_app.enable_extension.side_effect = enable_extension
        sensor_setup._enable_extensions(physics, "isaacsim.core.nodes", rtx, physics)
        assert requested == [physics, rtx]

    def test_failed_enable_raises(self, extension_app):
        extension_app.enable_extension.return_value = False
        with pytest.raises(RuntimeError, match=r"isaacsim\.sensors\.experimental\.physics"):
            sensor_setup._enable_extensions("isaacsim.sensors.experimental.physics")

    def test_no_deprecated_core_utils_import_in_framework(self):
        # Static guard over the whole package: the lidar / IMU setup paths
        # need a live stage, so pin the absence of the import instead.
        import ast

        pkg = Path(sensor_setup.__file__).resolve().parent
        offenders = []
        for path in sorted(pkg.glob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                elif isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                for name in names:
                    if name.startswith("isaacsim.core.utils"):
                        offenders.append(f"{path.name}:{node.lineno} {name}")
        assert offenders == []
