"""L3 sensor setup integration test.

Verifies ``isaac_devkit.sensors`` dispatches correctly for all four
sensor types (camera realsense, lidar_3d Ouster, lidar_2d Example_Rotary,
imu) on a minimal in-memory stage, and that the IMU mount-validation
rule rejects a non-RigidBody parent (ADR-0010 L3 + ADR-0006 IMU mount
constraint).

Each positive case supplies a legacy ros section and checks the returned
sensor or mount prim on the live stage.

Each test shells out to ``_sensor_setup_runner.py`` because
``SimulationApp`` is a process singleton.
"""

import json
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER_SCRIPT = Path(__file__).parent / "_sensor_setup_runner.py"
FRAMEWORK_DIR = REPO_ROOT / "framework"
CAMERA_CONFIG_DIR = REPO_ROOT / "src/config/camera"
PYTHON_SH = "/isaac-sim/python.sh"
SUBPROC_TIMEOUT_SEC = 180


def _run(yaml_path: Path, body_mode: str, *, report=False) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            PYTHON_SH, str(RUNNER_SCRIPT),
            "--yaml", str(yaml_path),
            "--script-dir", str(FRAMEWORK_DIR),
            "--body-mode", body_mode,
            *(["--report"] if report else []),
        ],
        capture_output=True,
        text=True,
        timeout=SUBPROC_TIMEOUT_SEC,
    )


def _dump(result: subprocess.CompletedProcess, label: str) -> str:
    return (
        f"\n--- {label} stdout ---\n{result.stdout}"
        f"\n--- {label} stderr ---\n{result.stderr}"
    )


# NOTE on exit codes: Kit's app.close() calls _exit(0) on the way down
# and swallows any sys.exit(N) that would otherwise propagate after it.
# Tests therefore key off stdout marker lines emitted by the runner
# ([SENSOR PRIM] / [RAISED]) instead of the subprocess returncode. If neither
# marker shows up, the runner crashed before reaching either branch and
# the assertion message surfaces both streams for diagnosis.


def _assert_setup_ok(result: subprocess.CompletedProcess, label: str, leaf: str) -> None:
    match = re.search(r"^\[SENSOR PRIM\] (\S+)$", result.stdout, re.MULTILINE)
    assert match, _dump(result, label)
    path = Path(match.group(1))
    assert Path("/World/Robot/base_link") in path.parents
    assert path.name == leaf


def _assert_setup_raised(result: subprocess.CompletedProcess, label: str, expected_substr: str) -> None:
    assert "[RAISED]" in result.stdout, (
        f"{label}: runner did not print the [RAISED] marker (setup_sensor "
        f"did not raise). " + _dump(result, label)
    )
    assert expected_substr in result.stdout, (
        f"{label}: [RAISED] marker present but message missing "
        f"{expected_substr!r}." + _dump(result, label)
    )


@pytest.fixture
def write_yaml(tmp_path):
    def _write(category: str, body: str) -> Path:
        p = tmp_path / f"{category}.yaml"
        p.write_text(body, encoding="utf-8")
        return p
    return _write


def test_imu_rejects_non_rigid_body_parent(write_yaml):
    yaml = write_yaml("imu_negative", textwrap.dedent("""\
        mount:
          parent_prim: "/World/Robot/base_link"
          pose:
            xyz: [0, 0, 0.1]
            rpy: [0, 0, 0]
        sensor:
          category: imu
          type: imu
          frequency_hz: 400
        ros:
          topic_prefix: "/imu"
          frame_id_prefix: "imu"
        """))
    result = _run(yaml, body_mode="xform")
    _assert_setup_raised(result, "imu_negative", "RigidBodyAPI")


def test_imu_setup_succeeds_on_rigid_body(write_yaml):
    yaml = write_yaml("imu_positive", textwrap.dedent("""\
        mount:
          parent_prim: "/World/Robot/base_link"
          pose:
            xyz: [0, 0, 0.1]
            rpy: [0, 0, 0]
        sensor:
          category: imu
          type: imu
          frequency_hz: 400
        ros:
          topic_prefix: "/imu"
          frame_id_prefix: "imu"
        """))
    result = _run(yaml, body_mode="rigid")
    _assert_setup_ok(result, "imu_positive", "imu_sensor")


def test_camera_realsense_setup_succeeds(write_yaml):
    # 首次執行時 Isaac Sim 可能需要下載 D455 資產，之後即可使用快取。
    yaml = write_yaml("camera_realsense", textwrap.dedent("""\
        mount:
          parent_prim: "/World/Robot/base_link"
          pose:
            xyz: [0.2, 0.0, 0.1]
            rpy: [0.0, 0.0, 0.0]
        sensor:
          category: camera
          type: realsense
          asset_suffix: "Isaac/Sensors/RealSense/D455/rsd455.usd"
        streams:
          color: true
          depth: true
          ir_left: false
          ir_right: false
          imu: false
        ros:
          topic_prefix: "/camera"
          frame_id_prefix: "camera"
        """))
    result = _run(yaml, body_mode="rigid")
    _assert_setup_ok(result, "camera_realsense", "RealSenseMount")


def _read_camera_report(yaml_path):
    result = _run(yaml_path, body_mode="rigid", report=True)
    match = re.search(r"^\[CAMERA REPORT\] (.+)$", result.stdout, re.MULTILINE)
    assert match, _dump(result, yaml_path.name)
    return json.loads(match[1])


def _assert_render_resolutions(cameras, path, expected):
    products = cameras[path]["render_products"]
    assert products, f"No render product targets {path}"
    for product_path, resolution in products.items():
        assert resolution == expected, product_path


def test_shipped_custom_camera_settings():
    cameras = _read_camera_report(CAMERA_CONFIG_DIR / "custom.yaml")
    mount = "/World/Robot/carriage/robot_camera_mount"
    assert set(cameras) == {f"{mount}/color", f"{mount}/depth"}
    for path, camera in cameras.items():
        assert "OmniSensorAPI" in camera["schemas"], path
        assert camera["tickRate"] == 30.0, path
        assert camera["focal"] == pytest.approx(0.18, abs=1e-4), path
        assert camera["hap"] == pytest.approx(0.36, abs=1e-4), path
        assert camera["vap"] == pytest.approx(0.2078461, abs=1e-4), path
        assert camera["hfov"] == pytest.approx(90.0, abs=0.5), path
        assert camera["vfov"] == pytest.approx(60.0, abs=0.5), path
        _assert_render_resolutions(cameras, path, [1280, 720])
    assert cameras[f"{mount}/depth"]["clip"] == pytest.approx([0.1, 15.0])
    near, far = cameras[f"{mount}/color"]["clip"]
    assert near == pytest.approx(1.0)
    assert far == pytest.approx(1e6, rel=1e-3)


def test_shipped_realsense_camera_settings():
    cameras = _read_camera_report(CAMERA_CONFIG_DIR / "realsense.yaml")
    root = "/World/Robot/carriage/RealSenseMount/RSD455"
    assert cameras[f"{root}/Camera_OmniVision_OV9782_Color"]["render_products"] == {}
    depth = cameras[f"{root}/Camera_Pseudo_Depth"]
    assert depth["focal"] == pytest.approx(1.93, abs=0.01)
    assert depth["hap"] == pytest.approx(3.896, abs=0.01)
    assert depth["vap"] == pytest.approx(2.453, abs=0.01)
    assert depth["clip"] == pytest.approx([0.4, 6.0])
    depth_products = depth["render_products"]
    assert list(depth_products.values()) == [[2048, 1080]], depth_products
    for path, camera in cameras.items():
        # RtxCamera.create(usd_path=...) 載入資產時，也會將 OmniSensorAPI 套用到左右紅外線相機。
        assert "OmniSensorAPI" in camera["schemas"], path
        assert camera["tickRate"] == 90.0, path
        assert camera["hfov"] == pytest.approx(90.532, abs=0.5), path
        assert camera["vfov"] == pytest.approx(64.871, abs=0.5), path


def test_lidar_3d_setup_succeeds(write_yaml):
    yaml = write_yaml("lidar_3d", textwrap.dedent("""\
        mount:
          parent_prim: "/World/Robot/base_link"
          pose:
            xyz: [0, 0, 0.5]
            rpy: [0, 0, 0]
        sensor:
          category: lidar
          type: lidar_3d
          config: "OS1"
          variant: "OS1_REV7_128ch10hz1024res"
        ros:
          topic_prefix: "/lidar_3d"
          frame_id_prefix: "lidar_3d"
          publish_type: "point_cloud"
        """))
    result = _run(yaml, body_mode="rigid")
    _assert_setup_ok(result, "lidar_3d", "lidar")


def test_lidar_2d_setup_succeeds(write_yaml):
    yaml = write_yaml("lidar_2d", textwrap.dedent("""\
        mount:
          parent_prim: "/World/Robot/base_link"
          pose:
            xyz: [0.2, 0, 0.1]
            rpy: [0, 0, 0]
        sensor:
          category: lidar
          type: lidar_2d
          config: "Example_Rotary_2D"
        ros:
          topic_prefix: "/scan"
          frame_id_prefix: "base_scan"
          publish_type: "laser_scan"
        """))
    result = _run(yaml, body_mode="rigid")
    _assert_setup_ok(result, "lidar_2d", "lidar")
