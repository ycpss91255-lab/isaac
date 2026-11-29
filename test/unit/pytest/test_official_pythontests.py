"""The official Python buckets use the existing scoped GPU workflow."""

import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
HELPER = ROOT / "script/ci/official_pythontests.sh"
BUCKET_COUNTS = {"asset": 17, "deprecated": 2, "core": 18, "sensors": 14}


def test_official_buckets_share_the_core_gpu_job_and_always_upload_reports():
    workflow = yaml.safe_load((ROOT / ".github/workflows/main.yaml").read_text())
    job = workflow["jobs"]["core-gpu"]
    assert "needs.changes.outputs.core == 'true'" in job["if"]
    inputs = job["with"]
    assert HELPER.name in (ROOT / inputs["run-script"]).read_text()
    assert inputs["artifact-path"].splitlines() == [
        "artifacts/startuptests", "artifacts/pythontests",
    ]
    assert inputs["artifact-when"] == "always"
    assert inputs["timeout-minutes"] >= 180


@pytest.fixture
def fake_docker(tmp_path, monkeypatch):
    (tmp_path / ".env.generated").write_text("DOCKER_HUB_USER=fixture\nIMAGE_NAME=isaac\n")
    docker = tmp_path / "docker"
    docker.write_text(
        """#!/usr/bin/env python3
import argparse
import json
import os
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

args = sys.argv[1:]
if args[0] == "container":
    args = args[1:]
if args[0] in ("rm", "kill"):
    with Path("cleanup").open("a") as calls:
        print(" ".join(args), file=calls)
    if args[0] == "kill" or "-f" in args or "--force" in args:
        Path("running-" + args[-1]).unlink(missing_ok=True)
    sys.exit(0)

bucket = args[args.index("--bucket") + 1]
output = args[args.index("--output") + 1]
with Path("calls").open("a") as calls:
    print(bucket, file=calls)
active = Path("active")
if active.is_dir():
    marker = active / bucket
    marker.touch()
    Path(f"concurrent-{bucket}").write_text(str(len(list(active.iterdir()))))
    time.sleep(0.5)
    marker.unlink()
assert args[:2] == ["run", "--rm"]
assert args[args.index("--name") + 1] == f"cc-test-project-{bucket}"
assert args[args.index("--workdir") + 1] == "/tmp"
assert output == f"/artifacts/{bucket}.xml"
assert args[args.index("--label") + 1] == "com.docker.compose.project=test-project"
assert args[args.index("--entrypoint") + 1] == "python3"
cache_mount, = (arg for arg in args if arg.endswith(":/isaac-sim/kit/cache"))
Path(f"cache-{bucket}").write_text(cache_mount.split(":", 1)[0])
logs_mount = next(arg for arg in args if arg.endswith(":/artifacts/kit-logs"))
logs = Path(logs_mount.split(":", 1)[0])
(logs / "kit.log").write_text("fixture Kit log")
mount = next(arg for arg in args if arg.endswith(":" + output))
report = Path(mount.split(":", 1)[0])
parser = argparse.ArgumentParser()
parser.add_argument("--script-args", required=True)
settings = parser.parse_args(args[args.index("/isaac-sim/run_tests.py") + 7:]).script_args
mode = os.environ["MODE"] if bucket == os.environ.get("MODE_BUCKET", "asset") else "pass"
if mode in ("hang-empty", "hang-truncated"):
    if mode == "hang-truncated":
        report.write_text("<testsuite")
    # The named container survives termination of the fake Docker client.
    running = Path("running-" + args[args.index("--name") + 1])
    running.touch()
    deadline = time.monotonic() + 10
    while running.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    sys.exit(1)
if mode == "missing":
    sys.exit(0)
if mode == "truncated":
    report.write_text("<testsuite")
    sys.exit(0)
hang_after_report = mode == "hang-failure"
if hang_after_report:
    mode = "failure"
count = {"asset": 17, "deprecated": 2, "core": 18, "sensors": 14}[bucket]
if mode == "short":
    count -= 1
suite = ET.Element("testsuite", name=f"pythontests.{bucket}", tests=str(count),
                   failures=str(int(mode == "failure")), errors=str(int(mode == "error")),
                   skipped=str(int(mode == "skip")), time="3.0")
for index in range(count):
    case = ET.SubElement(suite, "testcase", name=f"test-{index}")
    if index == 0 and mode in ("failure", "error", "skip"):
        ET.SubElement(case, "skipped" if mode == "skip" else mode)

def write_kit_results(extension, names, *, skipped=False):
    records = [
        dict(event="stop", test_type="unittest", test_id=f"{extension}.tests.{name}",
             passed=True, skipped=skipped, skip_reason="torch not installed" if skipped else "")
        for name in names
    ]
    directory = logs / ("exttest_" + extension.replace(".", "_"))
    directory.mkdir()
    (directory / "report.jsonl").write_text(chr(10).join(map(json.dumps, records)))

if bucket == "core":
    assert "--/exts/omni.kit.test/testExtDefaultTimeout=600" in settings.split()
    names = [
        f"test_usd_authoring.TestUsdAuthoring.test_neural_{kind}_controller_authored_and_discovered"
        for kind in ("mlp", "lstm")
    ]
    if os.environ["MODE"] == "unexpected-actuator-skip":
        names.append("test_other")
    write_kit_results("isaacsim.core.experimental.actuators", names, skipped=True)
if bucket == "sensors":
    assert "excludeTests/2=" in settings
    assert "TestTiledCameraSensor.test_tiled_data'" in settings
    names = [
        "test_rtx_camera.TestRtxCamera.test_camera_property",
        "test_rtx_camera.TestRtxCamera.test_wrap_regex_multiple_prims",
        "test_camera_sensor.TestCameraSensor.test_data",
        "test_single_view_depth_camera_sensor.TestSingleViewDepthCameraSensor.test_data",
    ]
    if os.environ["MODE"] == "missing-rtx":
        names.pop()
    write_kit_results("isaacsim.sensors.experimental.rtx", names)
ET.ElementTree(suite).write(report)
if hang_after_report:
    time.sleep(10)
sys.exit(23 if mode == "docker" else 0)
"""
    )
    docker.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("BASELINE_PROJECT", "test-project")
    monkeypatch.delenv("MODE_BUCKET", raising=False)
    monkeypatch.delenv("PYTHONTESTS_PARALLEL", raising=False)
    monkeypatch.delenv("BUCKET_TIMEOUT_SECONDS", raising=False)


def assert_bucket_launches(tmp_path, parallel):
    calls = (tmp_path / "calls").read_text().splitlines()
    if parallel:
        assert sorted(calls) == sorted(BUCKET_COUNTS)
    else:
        assert calls == list(BUCKET_COUNTS)
    for bucket in BUCKET_COUNTS:
        cache = f"cache.{bucket}" if parallel else "cache"
        expected = tmp_path / "isaac-sim/kit" / cache
        assert (tmp_path / f"cache-{bucket}").read_text() == str(expected)


@pytest.mark.parametrize("parallel", [False, True], ids=["serial", "parallel"])
@pytest.mark.parametrize(
    ("mode", "success", "diagnostic"),
    [
        ("pass", True, "sensors: 14/14 passed"),
        ("missing-rtx", False, "missing RTX regression"),
        ("unexpected-actuator-skip", False, "unexpected actuator skip"),
        ("failure", False, "failures=1"),
        ("error", False, "errors=1"),
        ("skip", False, "skipped=1"),
        ("missing", False, "Invalid pythontests report for asset"),
        ("truncated", False, "Invalid pythontests report for asset"),
        ("short", False, "expected at least 17"),
        ("docker", False, "Docker exited with status 23"),
    ],
)
def test_runs_buckets_and_checks_reports(
    tmp_path, monkeypatch, fake_docker, parallel, mode, success, diagnostic,
):
    if parallel:
        monkeypatch.setenv("PYTHONTESTS_PARALLEL", "1")
    monkeypatch.setenv("MODE", mode)
    reports = tmp_path / "artifacts" / "pythontests"
    reports.mkdir(parents=True)
    (reports / "asset.xml").write_text("stale report")
    result = subprocess.run(
        ["bash", HELPER], cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )

    output = result.stdout + result.stderr
    assert (result.returncode == 0) == success, output
    assert diagnostic in output
    for bucket, count in BUCKET_COUNTS.items():
        if bucket != "asset" or mode in ("pass", "docker", "missing-rtx", "unexpected-actuator-skip"):
            assert f"{bucket}: {count}/{count} passed" in output
        assert (reports / f"{bucket}.xml").is_file()
        assert list(reports.glob(f"{bucket}.*/kit.log"))
    assert (reports / "asset.xml").read_text() != "stale report"
    assert_bucket_launches(tmp_path, parallel)


@pytest.mark.parametrize("setting", [None, "0", "1"], ids=["default", "serial", "parallel"])
def test_bucket_execution_overlap(tmp_path, monkeypatch, fake_docker, setting):
    if setting is not None:
        monkeypatch.setenv("PYTHONTESTS_PARALLEL", setting)
    monkeypatch.setenv("MODE", "pass")
    (tmp_path / "active").mkdir()
    result = subprocess.run(["bash", HELPER], cwd=tmp_path, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
    peak = max(int((tmp_path / f"concurrent-{bucket}").read_text()) for bucket in BUCKET_COUNTS)
    if setting == "1":
        assert peak > 1
    else:
        assert peak == 1
    assert_bucket_launches(tmp_path, setting == "1")


@pytest.mark.parametrize("parallel", [False, True], ids=["serial", "parallel"])
@pytest.mark.parametrize(
    ("bucket", "mode"), [("deprecated", "hang-empty"), ("core", "hang-truncated")],
)
def test_bucket_timeout_removes_container_and_finishes_suite(
    tmp_path, monkeypatch, fake_docker, parallel, bucket, mode,
):
    if parallel:
        monkeypatch.setenv("PYTHONTESTS_PARALLEL", "1")
    monkeypatch.setenv("MODE", mode)
    monkeypatch.setenv("MODE_BUCKET", bucket)
    monkeypatch.setenv("BUCKET_TIMEOUT_SECONDS", "2")
    start = time.monotonic()
    result = subprocess.run(
        ["bash", HELPER], cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )
    # Allow time for the healthy buckets and cleanup, but less than the fake hang.
    assert time.monotonic() - start < 8, f"{bucket} exceeded its wall-clock limit"
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert f"{bucket}: timed out after 2s" in output
    container = f"cc-test-project-{bucket}"
    cleanup = [line.split() for line in (tmp_path / "cleanup").read_text().splitlines()]
    assert any(args[-1] == container for args in cleanup), cleanup
    assert not list(tmp_path.glob("running-*"))

    for name, count in BUCKET_COUNTS.items():
        suite = ET.parse(tmp_path / "artifacts" / "pythontests" / f"{name}.xml").getroot()
        assert suite.tag == "testsuite" and suite.get("name") == f"pythontests.{name}"
        if name == bucket:
            assert suite.get("tests") == suite.get("failures") == "1"
            assert len(suite.findall("testcase")) == 1
            assert suite.find("testcase[@name='bucket_timeout']/failure") is not None
        else:
            assert f"{name}: {count}/{count} passed" in output
            assert len(suite.findall("testcase")) == count
            for tag in ("failure", "error", "skipped"):
                assert suite.find(f"testcase/{tag}") is None
    assert_bucket_launches(tmp_path, parallel)


def test_bucket_timeout_appends_failure_to_valid_failing_report(tmp_path, monkeypatch, fake_docker):
    monkeypatch.setenv("MODE", "hang-failure")
    monkeypatch.setenv("MODE_BUCKET", "deprecated")
    monkeypatch.setenv("BUCKET_TIMEOUT_SECONDS", "2")
    result = subprocess.run(
        ["bash", HELPER], cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert "deprecated: timed out after 2s" in output

    suite = ET.parse(tmp_path / "artifacts" / "pythontests" / "deprecated.xml").getroot()
    assert suite.tag == "testsuite" and suite.get("name") == "pythontests.deprecated"
    assert suite.find("testcase[@name='test-0']/failure") is not None
    assert suite.find("testcase[@name='test-1']") is not None
    assert suite.find("testcase[@name='bucket_timeout']/failure") is not None
    assert int(suite.attrib["tests"]) == len(suite.findall("testcase")) == 3
    assert int(suite.attrib["failures"]) == len(suite.findall("testcase/failure")) == 2


def test_documented_bucket_timeouts_fit_step_budget():
    expected = {"asset": 900, "deprecated": 300, "core": 2700, "sensors": 5400}
    declaration = re.search(r"^declare -A bucket_limits=\(([^)\n]*)\)", HELPER.read_text(), re.M)
    assert declaration, f"{HELPER.name} should declare bucket_limits"
    defaults = {
        bucket: int(seconds)
        for bucket, seconds in re.findall(r"\[(\w+)\]=(\d+)(?=\s|$)", declaration[1])
    }
    assert defaults == expected

    for path in ("README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md"):
        readme = (ROOT / path).read_text()
        for bucket, seconds in defaults.items():
            match = re.search(rf"\b{bucket}\b[`\s:|=(\-]*(\d+)(?:s|seconds?)?\b", readme, re.I)
            assert match, f"{path} should give the default timeout in seconds for {bucket}"
            assert int(match[1]) == seconds, f"{path} disagrees with {HELPER.name} for {bucket}"

    workflow = yaml.safe_load((ROOT / ".github/workflows/main.yaml").read_text())
    minutes = workflow["jobs"]["core-gpu"]["with"]["step-timeout-minutes"]
    assert min(defaults.values()) > 0
    assert sum(defaults.values()) < minutes * 60
