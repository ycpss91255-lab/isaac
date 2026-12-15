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
    summary = "\n".join(checks.analyze(records))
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


def test_cli_reports_real_measurements(checks):
    import subprocess
    import sys

    run = subprocess.run([sys.executable, checks.__file__, "readme", FIXTURES / "nova_readme.jsonl"],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert "stamps=" in run.stdout and "gravity norm=" in run.stdout and "min=" in run.stdout
