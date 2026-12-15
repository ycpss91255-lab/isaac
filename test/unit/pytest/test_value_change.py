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


def test_imu_settling_transient_passes(checks, records):
    imu = next(r for r in records if r["kind"] == "imu" and "back_hawk" in r["prim"])
    first = dict(imu, stamp=0.3166666626930237,
                 lin_acc=[-9.84771728515625, 0.03289400041103363, -3.251315116882324])
    samples = [first, dict(imu, stamp=0.35, lin_acc=[9.8, 0, 0]),
               dict(imu, stamp=0.38, lin_acc=[9.81, 0, 0])]
    assert "median=9.81000" in checks.check_imu_gravity(samples)[0]


@pytest.mark.parametrize("values,median", [
    ([9.0, 9.0, 9.0], "9.0"),
    ([9.0, 9.0, 10.2], "9.0"),
    ([9.81, float("inf"), 9.81], "nan"),
])
def test_bad_imu_reports_source_and_acceleration(checks, records, values, median):
    imu = next(r for r in records if r["kind"] == "imu" and "back_hawk" in r["prim"])
    samples = [dict(imu, stamp=i, lin_acc=[value, 0, 0]) for i, value in enumerate(values)]
    other_stream = [r for r in records if r["kind"] == "imu" and r["prim"] != imu["prim"]]
    with pytest.raises(ValueError, match="imu.*back_hawk") as error:
        checks.check_imu_gravity(other_stream + samples)
    assert f"median={median}" in str(error.value)
    for sample in samples:
        if not 9.3 <= sample["lin_acc"][0] <= 10.3:
            assert f"stamp={sample['stamp']} lin_acc={sample['lin_acc']}" in str(error.value)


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


def _joints(checks, name):
    with (FIXTURES / name).open() as log:
        return checks.parse_records(log)


def test_navigating_robot_wheels_advance(checks):
    summary = "\n".join(checks.analyze_wheels(_joints(checks, "nova_nav_only.jsonl")))
    assert "joint_wheel_left" in summary and "joint_wheel_right" in summary


@pytest.mark.parametrize("wheel", ["joint_wheel_left", "joint_wheel_right"])
def test_stationary_robot_fails_the_wheel_check(checks, wheel):
    with pytest.raises(ValueError, match=rf"{wheel}.*total change=-?0\.00\d+.*expected") as error:
        checks.analyze_wheels(_joints(checks, "nova_static.jsonl"))
    assert "joint_wheel" in str(error.value)


def test_wheel_check_rejects_reversing_wheel(checks):
    records = _joints(checks, "nova_nav_only.jsonl")
    index = records[0]["names"].index("joint_wheel_left")
    records[20]["positions"][index] = records[0]["positions"][index]
    with pytest.raises(ValueError, match="joint_wheel_left.*not monotonic"):
        checks.analyze_wheels(records)


def test_wheel_check_rejects_frozen_simulation_time(checks):
    records = _joints(checks, "nova_nav_only.jsonl")
    records[10]["stamp"] = records[9]["stamp"]
    with pytest.raises(ValueError, match="joint_state.*stamp"):
        checks.analyze_wheels(records)
