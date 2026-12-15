import json
import signal
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.core

USD = "/fixtures/scene.usda"
CAMERA = "/MountedFixture/PayloadCamera"


@pytest.fixture
def scene_process(monkeypatch):
    child = MagicMock(pid=1234, returncode=130)
    child.__enter__.return_value = child
    child.poll.return_value = None
    stop = MagicMock()
    monkeypatch.setattr("os.killpg", stop)

    def launch(lines):
        def popen(command, *, stdout, stderr, start_new_session):
            assert stderr == subprocess.STDOUT and start_new_session
            stdout.writelines(line + "\n" for line in lines)
            stdout.flush()
            return child

        spawn = MagicMock(side_effect=popen)
        monkeypatch.setattr(subprocess, "Popen", spawn)
        return spawn

    return launch, child, stop


def playback(default_prim):
    return f"[isaac_driver] scene usd={USD} defaultPrim={default_prim} playing=True"


def mounted_records():
    records = [{"kind": kind, "status": "無此輸出"}
               for kind in ("joint_state", "depth", "imu", "lidar_3d", "lidar_2d")]
    records.append({"kind": "rgb", "prim": CAMERA, "count": 1})
    return records


@pytest.mark.parametrize("mounted", [False, True])
def test_observer_verifies_playback_and_interrupts_scene(
    tmp_path, load_ci_script, scene_process, mounted
):
    observer = load_ci_script("headless_readme_acceptance.py")
    launch, child, stop = scene_process
    lines = [playback("/MountedFixture" if mounted else "/World")]
    command = ["just", "run", "scene", USD]
    if mounted:
        lines.extend(map(json.dumps, mounted_records()))
        command.extend(["--ground", "--outputs", "joint_state,rgb,depth,imu,lidar_3d,lidar_2d"])
    spawn = launch(lines)
    observer.observe(tmp_path / "scene.log", USD, mounted)
    assert spawn.call_args.args == (command,)
    stop.assert_called_once_with(child.pid, signal.SIGINT)
    child.wait.assert_called_once_with(timeout=120)


@pytest.mark.parametrize(("default_prim", "camera", "count"), [
    ("/World", CAMERA, 1), ("/MountedFixture", "/Other/Camera", 1), ("/MountedFixture", CAMERA, 0),
])
def test_mounted_scene_rejects_incomplete_evidence(
    tmp_path, load_ci_script, scene_process, default_prim, camera, count
):
    observer = load_ci_script("headless_readme_acceptance.py")
    launch, child, stop = scene_process
    records = mounted_records()
    records[-1].update(prim=camera, count=count)
    launch([playback(default_prim), *map(json.dumps, records)])
    child.poll.return_value = child.returncode = 0
    with pytest.raises(RuntimeError, match="exited before playback verification"):
        observer.observe(tmp_path / "scene.log", USD, True)
    stop.assert_not_called()


def test_stuck_scene_is_killed_after_interrupt(tmp_path, load_ci_script, scene_process):
    observer = load_ci_script("headless_readme_acceptance.py")
    launch, child, stop = scene_process
    launch([playback("/World")])
    child.wait.side_effect = [subprocess.TimeoutExpired("scene", 120), -signal.SIGKILL]
    with pytest.raises(RuntimeError, match="did not stop within 120 seconds"):
        observer.observe(tmp_path / "scene.log", USD, False)
    assert [call.args for call in stop.call_args_list] == [
        (child.pid, signal.SIGINT), (child.pid, signal.SIGKILL),
    ]


@pytest.mark.parametrize("stamps,passes", [([1.0, 2.0], True), ([1.0, 1.0], False)])
def test_mounted_rgb_time(tmp_path, load_ci_script, scene_process, stamps, passes):
    observer = load_ci_script("headless_readme_acceptance.py")
    launch, child, stop = scene_process
    records = mounted_records()
    camera = records.pop()
    records.extend(dict(camera, stamp=stamp) for stamp in stamps)
    launch([playback("/MountedFixture"), *map(json.dumps, records)])
    if passes:
        observer.observe(tmp_path / "scene.log", USD, True, values=True)
    else:
        with pytest.raises(RuntimeError, match=r"PayloadCamera.*1\.0.*1\.0"):
            observer.observe(tmp_path / "scene.log", USD, True, values=True)
    stop.assert_called_once_with(child.pid, signal.SIGINT)


def test_nova_values_wait_for_sensor_evidence(tmp_path, load_ci_script, scene_process):
    observer = load_ci_script("headless_readme_acceptance.py")
    launch, child, stop = scene_process
    fixture = Path(__file__).resolve().parents[2] / "fixtures/nova_readme.jsonl"
    samples = [json.loads(line) for line in fixture.read_text().splitlines()]
    for sample in samples:
        if sample["kind"] == "imu" and "chassis_imu" in sample["prim"]:
            sample["lin_acc"] = [0.0, 0.0, 0.0]
    launch([playback("/nova_carter"), *map(json.dumps, samples)])
    with pytest.raises(RuntimeError, match=r"imu.*chassis_imu.*norm=0\.0"):
        observer.observe(tmp_path / "scene.log", USD, False, values=True)
    stop.assert_called_once_with(child.pid, signal.SIGINT)


def _wheel_lines(name):
    from pathlib import Path

    return (Path(__file__).resolve().parents[2] / "fixtures" / name).read_text().splitlines()


@pytest.mark.parametrize(("fixture", "passes"), [("nova_nav_only.jsonl", True), ("nova_static.jsonl", False)])
def test_wheel_run_judges_real_nova_carter_logs(tmp_path, load_ci_script, scene_process, fixture, passes):
    observer = load_ci_script("headless_readme_acceptance.py")
    launch, child, stop = scene_process
    usd = "https://example.test/nova_carter.usd"
    launch([f"[isaac_driver] scene usd={usd} defaultPrim=/nova_carter playing=True", *_wheel_lines(fixture)])
    command = ["just", "run", "scene", usd, "--ground", "--outputs", "joint_state"]
    if passes:
        observer.observe(tmp_path / "scene.log", usd, False, command, values="wheels")
        stop.assert_called_once_with(child.pid, signal.SIGINT)
    else:
        with pytest.raises(RuntimeError, match="joint_wheel_left.*expected"):
            observer.observe(tmp_path / "scene.log", usd, False, command, values="wheels")
