import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_TEST_DIR = Path(__file__).resolve().parents[2]
if str(_TEST_DIR) not in sys.path:
    sys.path.insert(0, str(_TEST_DIR))

from test_assets import fetch_test_asset  # noqa: E402

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER_SCRIPT = Path(__file__).parent / "_build_scene_runner.py"
PYTHON_SH = "/isaac-sim/python.sh"
RUN_TIMEOUT_SEC = 600
CONFIG_READ_RE = re.compile(r"(?:.*\[py stderr\]: )?\[config\] read: (.+)")


def _run_adapter(robot_usd, object_usd, *extra_args, config=None):
    result = subprocess.run(
        [
            PYTHON_SH,
            str(RUNNER_SCRIPT),
            "--repo-root",
            str(REPO_ROOT),
            "--robot-usd",
            str(robot_usd),
            "--object-usd",
            str(object_usd),
            *extra_args,
        ],
        env={**os.environ, "ISAAC_CONFIG": str(config)} if config else None,
        capture_output=True,
        text=True,
        timeout=RUN_TIMEOUT_SEC,
    )
    if result.returncode != 0 or "[ADAPTER OK]" not in result.stdout:
        sys.stderr.write(
            f"\n--- build_scene_runner stdout ---\n{result.stdout}"
            f"\n--- stderr ---\n{result.stderr}\n"
        )
    return result


@pytest.fixture(scope="module")
def adapter_run():
    return _run_adapter(fetch_test_asset("jetbot"), fetch_test_asset("nvidia_cube"))


@pytest.fixture(scope="module")
def mount_root_run(tmp_path_factory):
    root = tmp_path_factory.mktemp("models")
    robot_rel = "usd/robot/test/jetbot.usd"
    object_rel = "usd/prop/test/nvidia_cube.usd"
    robot_usd = fetch_test_asset("jetbot")
    object_usd = fetch_test_asset("nvidia_cube")
    for source, relative_path in ((robot_usd, robot_rel), (object_usd, object_rel)):
        destination = root / relative_path
        destination.parent.mkdir(parents=True)
        shutil.copy(source, destination)

    config = root / "runtime.toml"
    config.write_text(f"[models]\nsearch_path = {json.dumps([str(root)])}\n")
    result = _run_adapter(
        robot_usd, object_usd,
        "--robot-rel", robot_rel,
        "--object-rel", object_rel,
        config=config,
    )
    return result, config


def test_mount_root_runner_clean_exit(mount_root_run):
    result, _ = mount_root_run
    assert result.returncode == 0, result.stderr
    assert "[EXIT CLEAN]" in result.stdout


def test_mount_root_spawns_robot_and_object(mount_root_run):
    result, _ = mount_root_run
    match = re.search(
        r"\[ADAPTER OK\] ground=\w+ light=\w+ robot=True objects=(\d+)", result.stdout
    )
    assert match, result.stdout
    assert int(match.group(1)) >= 1
    assert "[ADAPTER CHASSIS] valid=True" in result.stdout.splitlines()


def test_mount_root_reports_config_file(mount_root_run):
    result, config = mount_root_run
    match = next(
        (m for line in result.stderr.splitlines() if (m := CONFIG_READ_RE.fullmatch(line))),
        None,
    )
    assert match, result.stderr
    files = match.group(1).split(", ")
    assert len(files) == 2
    assert files[0].endswith("config/config.toml")
    assert files[1] == str(config)


def test_adapter_runner_clean_exit(adapter_run):
    assert adapter_run.returncode == 0, "build_scene_runner exited non-zero"
    assert "[EXIT CLEAN]" in adapter_run.stdout
    assert "[RAISED]" not in adapter_run.stdout


def test_adapter_spawns_ground_light_robot(adapter_run):
    m = re.search(
        r"\[ADAPTER OK\] ground=(\w+) light=(\w+) robot=(\w+) objects=(\d+)",
        adapter_run.stdout,
    )
    assert m, f"no [ADAPTER OK] marker:\n{adapter_run.stdout}"
    assert m.group(1) == "True", "ground plane not spawned at /World/ground"
    assert m.group(2) == "True", "distant light not spawned at /World/light"
    assert m.group(3) == "True", "robot USD not spawned at /World/Robot"
    assert int(m.group(4)) >= 1, "no object instance spawned under /World/Objects"

    chassis = re.search(r"\[ADAPTER CHASSIS\] valid=(\w+)", adapter_run.stdout)
    assert chassis, f"no [ADAPTER CHASSIS] marker:\n{adapter_run.stdout}"
    assert chassis.group(1) == "True", (
        "/World/Robot/chassis did not resolve through the adapter "
        "reference (defaultPrim regression?)"
    )


def test_adapter_spawns_mobility_dynamic_object(adapter_run):
    assert (
        "[ADAPTER OBJECT] path=/World/Objects/nvidia_cube_0_0 valid=True rigidbody=True"
        in adapter_run.stdout.splitlines()
    )


def test_adapter_composes_selected_gripper_variant(adapter_run):
    assert (
        "[ADAPTER VARIANT] Physics=Physx_Loop right_outer_finger_joint=PhysicsRevoluteJoint"
        in adapter_run.stdout.splitlines()
    ), adapter_run.stdout


def test_adapter_spawns_with_identity_orientation(adapter_run):
    import re

    found = re.findall(
        r"\[ADAPTER ORIENT\] path=(\S+) quat=\(([^)]*)\)", adapter_run.stdout
    )
    assert found, f"no [ADAPTER ORIENT] marker:\n{adapter_run.stdout}"

    for path, quat_str in found:
        w, x, y, z = (float(v) for v in quat_str.split(","))
        assert (w, x, y, z) == pytest.approx((1.0, 0.0, 0.0, 0.0), abs=1e-6), (
            f"{path} spawned rotated: orient=({w}, {x}, {y}, {z}); the scene "
            "scene says rpy [0,0,0] so this must be identity. (0,1,0,0) means "
            "the (w,x,y,z) quaternion reached the spawner as (x,y,z,w)."
        )



def test_adapter_preserves_collision_schemas(adapter_run):
    colliders = dict(re.findall(r"\[ADAPTER COLLIDER\] path=(\S+) schemas=(\S+)", adapter_run.stdout))
    ground = "/World/ground/GroundPlane/CollisionPlane"
    assert set(colliders[ground].split(",")) == {"PhysicsCollisionAPI"}
    assert set(colliders["/World/Objects/nvidia_cube_0_0"].split(",")) == {
        "PhysicsCollisionAPI", "PhysicsMassAPI", "PhysicsRigidBodyAPI", "PhysxRigidBodyAPI",
    }
