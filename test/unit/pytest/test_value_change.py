from pathlib import Path

import pytest

pytestmark = pytest.mark.headless
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


@pytest.fixture
def checks(load_ci_script):
    return load_ci_script("value_change.py")


@pytest.fixture
def records(checks):
    with (FIXTURES / "nova_readme.jsonl").open() as log:
        return checks.parse_records(log)


def test_readme_measurements(checks, records):
    summary = "\n".join(checks.analyze(records, "readme"))
    for item in ("joint_state", "chassis_imu", "back_hawk", "front_RPLidar", "rear_RPLidar", "PandarXT", "front_owl"):
        assert item in summary


@pytest.mark.parametrize("stamps", [[1.0], [1.0, 1.0], [2.0, 1.0], [1.0, float("nan")]])
def test_rejects_bad_simulation_time(checks, records, stamps):
    joint = next(r for r in records if r["kind"] == "joint_state")
    samples = [dict(joint, stamp=stamp) for stamp in stamps]
    with pytest.raises(ValueError, match="joint_state.*stamp") as error:
        checks.check_stamps_increase(samples, "joint_state", joint["prim"])
    assert str(stamps) in str(error.value)


@pytest.mark.parametrize("acc", [[9.0, 0, 0], [0, float("inf"), 9.81]])
def test_bad_imu_reports_source_and_acceleration(checks, records, acc):
    imu = next(r for r in records if r["kind"] == "imu")
    imu["lin_acc"] = acc
    with pytest.raises(ValueError, match="imu.*back_hawk") as error:
        checks.check_imu_gravity(records)
    assert str(acc) in str(error.value)


@pytest.mark.parametrize("kind,high", [("lidar_3d", 0.4), ("lidar_2d", float("inf"))])
def test_rejects_constant_or_nonfinite_lidar(checks, records, kind, high):
    scan = next(r for r in records if r["kind"] == kind and r.get("count"))
    scan.update(min=0.4, max=high)
    with pytest.raises(ValueError, match=kind) as error:
        checks.check_lidar(records)
    assert scan["prim"] in str(error.value) and str(high) in str(error.value)


@pytest.mark.parametrize("kind", ["lidar_2d", "lidar_3d"])
def test_lidar_requires_some_returns(checks, records, kind):
    for scan in records:
        if scan["kind"] == kind and "count" in scan:
            scan.update(count=0, min=None, max=None)
    with pytest.raises(ValueError, match=kind + ".*0"):
        checks.check_lidar(records)


@pytest.mark.parametrize("field", ["orientation", "ang_vel"])
def test_imu_vectors_must_be_finite(checks, records, field):
    sample = next(r for r in records if r["kind"] == "imu")
    sample[field][1] = float("nan")
    with pytest.raises(ValueError, match=rf"imu.*back_hawk.*{field}=.*nan"):
        checks.check_imu_gravity(records)


def test_single_colour_pixels_fail_despite_full_rgb_range(checks, capsys):
    import json
    import runpy
    from types import SimpleNamespace

    import numpy as np

    report = runpy.run_path(str(FIXTURES / "headless_value_driver.py"))["rgb_pixels"]
    pixels = np.full((8, 8, 3), (255, 0, 0), dtype=np.uint8)
    assert pixels.min() == 0 and pixels.max() == 255
    report("/Camera", SimpleNamespace(data=pixels, stamp=2.0))
    record = json.loads(capsys.readouterr().out)
    rgb = dict(kind="rgb", prim="/Camera", stamp=2.0)
    with pytest.raises(ValueError, match="rgb_pixels /Camera.*std=.*0.0"):
        checks.check_rgb_not_flat([rgb, record])


@pytest.fixture
def moving(checks):
    with (FIXTURES / "nova_driver.jsonl").open() as log:
        return checks.parse_records(log)


def test_recorded_drive_passes_after_joint_reordering(checks, moving):
    for joint in (r for r in moving if r["kind"] == "joint_state"):
        joint["names"].reverse()
        joint["positions"].reverse()
    rows = "\n".join(checks.analyze(moving, "driver"))
    for item in ("wheel_command", "60.0", "joint_wheel_left", "joint_wheel_right", "rgb_pixels", "spatial std"):
        assert item in rows


@pytest.mark.parametrize("name", ["joint_wheel_left", "joint_wheel_right"])
def test_each_commanded_wheel_must_move(checks, moving, name):
    for joint in (r for r in moving if r["kind"] == "joint_state"):
        joint["positions"][joint["names"].index(name)] = 0.125
    with pytest.raises(ValueError, match=rf"{name}.*before=0.125 after=0.125 delta=0.0"):
        checks.check_wheels_moved(moving)


def test_commands_must_match_joint_state_times(checks, moving):
    command = next(r for r in moving if r["kind"] == "wheel_command" and r["left"] > 0)
    command["stamp"] = 0.32
    with pytest.raises(ValueError, match="wheel_command.*stamps=.*0.32.*joint_state"):
        checks.check_wheels_moved(moving)


@pytest.mark.parametrize("fixture,mode,code", [
    ("nova_driver.jsonl", "driver", 0),
    ("nova_stationary.jsonl", "driver", 1),
    ("nova_readme.jsonl", "readme", 0),
])
def test_cli_reports_real_measurements(checks, fixture, mode, code):
    import subprocess
    import sys

    run = subprocess.run([sys.executable, checks.__file__, mode, str(FIXTURES / fixture)],
                         capture_output=True, text=True)
    assert run.returncode == code, run.stderr
    if code:
        assert "wheel_command" in run.stderr and "(0.0, 0.0)" in run.stderr
        assert "joint_wheel_left" in run.stderr and "joint_wheel_right" in run.stderr and "delta=" in run.stderr
    else:
        assert "stamps=" in run.stdout and "gravity norm=" in run.stdout and "min=" in run.stdout
