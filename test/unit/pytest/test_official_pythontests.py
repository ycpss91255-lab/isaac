import json
import re
import shlex
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml
from test_workflow_pins import _run_gpu_job

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
HELPER = ROOT / "script/ci/official_pythontests.sh"
CAMERA_TESTS = "/isaac-sim/extsDeprecated/isaacsim.sensors.camera/isaacsim/sensors/camera/tests"


@pytest.mark.parametrize("part", ["pythontests-asset", "pythontests-core", "pythontests-sensors"])
def test_official_bucket_jobs_always_upload_reports(part):
    workflow = yaml.safe_load((ROOT / ".github/workflows/main.yaml").read_text())
    job = workflow["jobs"][f"core-gpu-{part}"]
    assert "needs.changes.outputs.core == 'true'" in job["if"]
    inputs = job["with"]
    assert HELPER.name in (ROOT / inputs["run-script"]).read_text()
    assert inputs["artifact-path"].splitlines() == ["artifacts/pythontests"]
    assert inputs["artifact-name"] == f"official-tests-{part}"
    assert inputs["artifact-when"] == "always"


def _prepare_bucket_runner(tmp_path, monkeypatch, mode="pass"):
    (tmp_path / ".env.generated").write_text("DOCKER_HUB_USER=fixture\nIMAGE_NAME=isaac\n")
    shutil.copytree(ROOT / "test/fixtures/official-camera-6.2.0.1", tmp_path / "image-tests")
    docker = tmp_path / "docker"
    docker.write_text(
        """#!/usr/bin/env python3
import os
import shutil
import sys
from pathlib import Path

args = sys.argv[1:]
if args[0] == "container":
    args = args[1:]
if args[0] in ("rm", "kill"):
    with Path("cleanup").open("a") as calls:
        print(" ".join(args), file=calls)
    if args[0] == "rm" and os.environ.get("RM_FAILS") == "1":
        sys.exit(1)
    if args[0] == "kill" or "-f" in args or "--force" in args:
        Path("running-" + args[-1]).unlink(missing_ok=True)
    sys.exit(0)

camera_tests = os.environ["FIXTURE_CAMERA_TESTS"]
paths = {
    "/isaac-sim/run_tests.py": str(Path("run_tests.py").resolve()),
    camera_tests: str(Path("image-tests").resolve()),
}
for index, arg in enumerate(args):
    if arg == "-v":
        source, target, *_ = args[index + 1].split(":")
        paths[target] = source
command = args[args.index("fixture/isaac:test") + 1:]
if "--bucket" not in args:
    assert args[args.index("--name") + 1] == "cc-test-project-sensors-patch"
    overlay = Path(paths["/patched"])
    assert overlay.stat().st_mode & 0o777 == 0o777
    Path("patched-source").write_text(str(overlay))
    os.execv("/bin/bash", ["bash", *(paths.get(arg, arg) for arg in command)])
bucket = args[args.index("--bucket") + 1]
if bucket == "sensors":
    mounted = Path("launched-camera-tests")
    mounted.mkdir()
    for target, source in paths.items():
        if str(Path(target).parent) == camera_tests:
            assert source + ":" + target + ":ro" in args
            shutil.copyfile(source, mounted / Path(target).name)
output = args[args.index("--output") + 1]
with Path("calls").open("a") as calls:
    print(bucket, file=calls)
assert args[:2] == ["run", "--rm"]
name = args[args.index("--name") + 1]
assert name == f"cc-test-project-{bucket}"
assert args[args.index("--workdir") + 1] == "/tmp"
assert Path(output).parent == Path("/artifacts")
assert args[args.index("--label") + 1] == "com.docker.compose.project=test-project"
assert args[args.index("--entrypoint") + 1] == "python3"
assert output in paths
os.environ["FIXTURE_CONTAINER_NAME"] = name
os.environ["FIXTURE_KIT_LOGS"] = paths["/artifacts/kit-logs"]
(Path(paths["/artifacts/kit-logs"]) / "kit.log").write_text("fixture Kit log")
os.execv(sys.executable, [sys.executable, *(paths.get(arg, arg) for arg in command)])
"""
    )
    docker.chmod(0o755)
    (tmp_path / "run_tests.py").write_text(
        """import argparse
import json
import os
import shlex
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--suite", choices=["pythontests"], required=True)
parser.add_argument("--bucket", required=True)
parser.add_argument("--output", type=Path, required=True)
parser.add_argument("--script-args", default="")
args = parser.parse_args()
bucket = args.bucket
report = args.output
logs = Path(os.environ["FIXTURE_KIT_LOGS"])
settings = shlex.split(args.script_args)
mode = os.environ["MODE"] if bucket == os.environ.get("MODE_BUCKET", "asset") else "pass"
if mode in ("hang-empty", "hang-truncated"):
    if mode == "hang-truncated":
        report.write_text("<testsuite")
    running = Path("running-" + os.environ["FIXTURE_CONTAINER_NAME"])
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
    assert "--/exts/omni.kit.test/testExtDefaultTimeout=600" in settings
    names = [
        f"test_usd_authoring.TestUsdAuthoring.test_neural_{kind}_controller_authored_and_discovered"
        for kind in ("mlp", "lstm")
    ]
    if os.environ["MODE"] == "unexpected-actuator-skip":
        names.append("test_other")
    write_kit_results("isaacsim.core.experimental.actuators", names, skipped=True)
if bucket == "sensors":
    for script in Path(__file__).with_name("tests").glob("tests-isaacsim.sensors*.sh"):
        subprocess.run([str(script), "--no-window", *settings], check=True)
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
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("BASELINE_PROJECT", "test-project")
    monkeypatch.delenv("MODE_BUCKET", raising=False)
    monkeypatch.delenv("RM_FAILS", raising=False)
    monkeypatch.delenv("BUCKET_TIMEOUT_SECONDS", raising=False)
    monkeypatch.setenv("MODE", mode)
    monkeypatch.setenv("FIXTURE_CAMERA_TESTS", CAMERA_TESTS)
    reports = tmp_path / "artifacts" / "pythontests"
    reports.mkdir(parents=True)
    (reports / "asset.xml").write_text("stale report")
    return reports


def test_sensors_overlay_mount_uses_job_workspace(tmp_path, monkeypatch):
    workspace = tmp_path / "job"
    workspace.mkdir()
    runner_tmp = tmp_path / "runner-tmp"
    runner_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(runner_tmp))
    reports = _prepare_bucket_runner(workspace, monkeypatch)

    result = subprocess.run(
        ["bash", HELPER, "sensors"], cwd=workspace, capture_output=True, text=True, timeout=15,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    source = Path((workspace / "patched-source").read_text()).resolve()
    assert not source.is_relative_to(runner_tmp)
    assert source.is_relative_to(workspace)
    assert not source.is_relative_to(reports)
    assert not source.parent.exists()


def test_sensors_launches_with_patched_camera_tests(tmp_path, monkeypatch):
    _prepare_bucket_runner(tmp_path, monkeypatch)
    result = subprocess.run(["bash", HELPER, "sensors"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    originals = tmp_path / "image-tests"
    mounted = tmp_path / "launched-camera-tests"
    assert sorted(p.name for p in mounted.glob("*.py")) == sorted(p.name for p in originals.glob("*.py"))
    for path in originals.glob("*.py"):
        assert (mounted / path.name).read_bytes() != path.read_bytes()


def test_sensors_rejects_changed_official_source_before_launch(tmp_path, monkeypatch):
    _prepare_bucket_runner(tmp_path, monkeypatch)
    source = tmp_path / "image-tests/test_camera_view_sensor.py"
    with source.open("a") as output:
        output.write("# new upstream revision\n")
    result = subprocess.run(["bash", HELPER, "sensors"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode != 0
    assert "IsaacSim#966" in result.stderr
    assert not (tmp_path / "calls").exists()


def test_core_runs_without_preparing_camera_tests(tmp_path, monkeypatch):
    _prepare_bucket_runner(tmp_path, monkeypatch)
    (tmp_path / "image-tests/test_camera_view_sensor.py").unlink()

    result = subprocess.run(
        ["bash", HELPER, "core"], cwd=tmp_path, capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "calls").read_text().splitlines() == ["core"]


def test_only_experimental_rtx_receives_tiled_data_exclusion(tmp_path, monkeypatch):
    _prepare_bucket_runner(tmp_path, monkeypatch)
    scripts = tmp_path / "tests"
    scripts.mkdir()
    sensors = (
        "camera", "camera.ui", "experimental.physics", "experimental.rtx",
        "physics", "physics.examples", "physics.nodes", "physics.ui",
        "physx", "physx.examples", "physx.ui", "rtx", "rtx.nodes", "rtx.ui",
    )
    for sensor in sensors:
        script = scripts / f"tests-isaacsim.sensors.{sensor}.sh"
        script.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            "from pathlib import Path\n"
            "Path(__file__).with_suffix('.json').write_text(json.dumps(sys.argv[1:]))\n"
        )
        script.chmod(0o755)

    result = subprocess.run(["bash", HELPER, "sensors"], check=False, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr

    kit = "--/exts/omni.kit.test/"
    tiled_case = (
        "isaacsim.sensors.experimental.rtx.tests.test_tiled_camera_sensor."
        "TestTiledCameraSensor.test_tiled_data"
    )
    rtx_override = f"{kit}testExtArgs/2={kit}excludeTests/2={tiled_case}"
    for sensor in sensors:
        argv = json.loads((scripts / f"tests-isaacsim.sensors.{sensor}.json").read_text())
        profile_args = [
            shlex.split(arg) for arg in argv
            if arg.startswith((kit + "testExtArgs", kit + "excludeTests", kit + "includeTests"))
        ]
        expected = [[rtx_override]] if sensor == "experimental.rtx" else []
        assert profile_args == expected, f"isaacsim.sensors.{sensor}"


@pytest.mark.parametrize(
    ("mode", "success", "diagnostic"),
    [
        ("pass", True, "sensors: 14/14 passed"),
        ("missing-rtx", False, "missing RTX regression"),
        ("unexpected-actuator-skip", False, "unexpected actuator skip"),
        ("failure", False, "failures=1"),
        ("error", False, "errors=1"),
        ("skip", False, "skipped=1"),
        ("missing", False, "Invalid pythontests report"),
        ("truncated", False, "Invalid pythontests report"),
        ("short", False, "expected at least 17"),
        ("docker", False, "Docker exited with status 23"),
    ],
)
def test_runs_buckets_serially_and_checks_reports(
    tmp_path, monkeypatch, mode, success, diagnostic,
):
    reports = _prepare_bucket_runner(tmp_path, monkeypatch, mode)
    result = subprocess.run(
        ["bash", HELPER], check=False, cwd=tmp_path, capture_output=True, text=True,
    )

    assert (result.returncode == 0) == success, result.stdout + result.stderr
    assert (tmp_path / "calls").read_text().splitlines() == ["asset", "deprecated", "core", "sensors"]
    assert diagnostic in result.stdout + result.stderr
    assert (reports / "deprecated.xml").is_file()
    assert list(reports.glob("sensors.*/kit.log"))
    assert (reports / "asset.xml").read_text() != "stale report"


@pytest.mark.parametrize(
    ("bucket", "mode"), [("deprecated", "hang-empty"), ("core", "hang-truncated")],
)
def test_bucket_timeout_removes_container_and_finishes_suite(
    tmp_path, monkeypatch, bucket, mode,
):
    reports = _prepare_bucket_runner(tmp_path, monkeypatch, mode)
    monkeypatch.setenv("MODE_BUCKET", bucket)
    monkeypatch.setenv("BUCKET_TIMEOUT_SECONDS", "2")
    start = time.monotonic()
    result = subprocess.run(
        ["bash", HELPER], check=False, cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )
    assert time.monotonic() - start < 8, f"{bucket} exceeded its wall-clock limit"
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert f"{bucket}: timed out after 2s" in output
    container = f"cc-test-project-{bucket}"
    cleanup = [line.split() for line in (tmp_path / "cleanup").read_text().splitlines()]
    assert any(args[-1] == container for args in cleanup), cleanup
    assert not list(tmp_path.glob("running-*"))

    counts = {"asset": 17, "deprecated": 2, "core": 18, "sensors": 14}
    assert (tmp_path / "calls").read_text().splitlines() == list(counts)
    for name, count in counts.items():
        suite = ET.parse(reports / f"{name}.xml").getroot()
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


def test_requested_bucket_times_out_and_removes_container(tmp_path, monkeypatch):
    reports = _prepare_bucket_runner(tmp_path, monkeypatch, "hang-empty")
    monkeypatch.setenv("MODE_BUCKET", "deprecated")
    monkeypatch.setenv("BUCKET_TIMEOUT_SECONDS", "2")
    result = subprocess.run(
        ["bash", HELPER, "deprecated"], check=False, cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )

    assert result.returncode != 0
    assert "deprecated: timed out after 2s" in result.stderr
    assert (tmp_path / "calls").read_text().splitlines() == ["deprecated"]
    assert (tmp_path / "cleanup").read_text().splitlines() == ["rm -f cc-test-project-deprecated"]
    assert not (tmp_path / "running-cc-test-project-deprecated").exists()
    suite = ET.parse(reports / "deprecated.xml").getroot()
    assert suite.find("testcase[@name='bucket_timeout']/failure") is not None


def test_bucket_timeout_warns_when_container_cleanup_fails(tmp_path, monkeypatch):
    bucket = "deprecated"
    reports = _prepare_bucket_runner(tmp_path, monkeypatch, "hang-empty")
    monkeypatch.setenv("MODE_BUCKET", bucket)
    monkeypatch.setenv("BUCKET_TIMEOUT_SECONDS", "2")
    monkeypatch.setenv("RM_FAILS", "1")
    result = subprocess.run(
        ["bash", HELPER], check=False, cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )

    assert result.returncode != 0, result.stdout + result.stderr
    assert f"{bucket}: timed out after 2s" in result.stderr
    suite = ET.parse(reports / f"{bucket}.xml").getroot()
    assert suite.find("testcase[@name='bucket_timeout']/failure") is not None
    container = f"cc-test-project-{bucket}"
    assert any(
        "failed to remove container" in line and container in line
        for line in result.stderr.splitlines()
    ), result.stderr


def test_bucket_timeout_appends_failure_to_valid_failing_report(tmp_path, monkeypatch):
    reports = _prepare_bucket_runner(tmp_path, monkeypatch, "hang-failure")
    monkeypatch.setenv("MODE_BUCKET", "deprecated")
    monkeypatch.setenv("BUCKET_TIMEOUT_SECONDS", "2")
    result = subprocess.run(
        ["bash", HELPER], check=False, cwd=tmp_path, capture_output=True, text=True, timeout=15,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert "deprecated: timed out after 2s" in output

    suite = ET.parse(reports / "deprecated.xml").getroot()
    assert suite.tag == "testsuite" and suite.get("name") == "pythontests.deprecated"
    assert suite.find("testcase[@name='test-0']/failure") is not None
    assert suite.find("testcase[@name='test-1']") is not None
    assert suite.find("testcase[@name='bucket_timeout']/failure") is not None
    assert int(suite.attrib["tests"]) == len(suite.findall("testcase")) == 3
    assert int(suite.attrib["failures"]) == len(suite.findall("testcase/failure")) == 2


def test_documented_bucket_timeouts_fit_step_budget(tmp_path):
    expected = {"asset": 900, "deprecated": 300, "core": 2700, "sensors": 4500}
    declaration = re.search(r"^declare -A bucket_limits=\(([^)\n]*)\)", HELPER.read_text(), re.MULTILINE)
    assert declaration, f"{HELPER.name} should declare bucket_limits"
    defaults = {
        bucket: int(seconds)
        for bucket, seconds in re.findall(r"\[(\w+)\]=(\d+)(?=\s|$)", declaration[1])
    }
    assert defaults == expected

    guide = (ROOT / "doc/test/TEST.md").read_text(encoding="utf-8")
    timeout_line, = (line for line in guide.splitlines() if "BUCKET_TIMEOUT_SECONDS" in line)
    documented = re.findall(r"`(\w+)`\s*(\d+)s\b", timeout_line)
    assert {bucket: int(seconds) for bucket, seconds in documented} == defaults

    jobs = yaml.safe_load((ROOT / ".github/workflows/main.yaml").read_text())["jobs"]
    job_buckets = {
        "core-gpu-pythontests-asset": ["asset", "deprecated"],
        "core-gpu-pythontests-core": ["core"],
        "core-gpu-pythontests-sensors": ["sensors"],
    }
    for job_id, buckets in job_buckets.items():
        inputs = jobs[job_id]["with"]
        part = job_id.removeprefix("core-gpu-")
        assert f"ISAAC_GPU_PART={part}" in inputs["script-env"].splitlines()
        _, calls = _run_gpu_job(tmp_path / part, inputs["script-env"])
        assert [call[1:] for call in calls if call[0] == HELPER.name] == [buckets]
        bucket_seconds = sum(defaults[bucket] for bucket in buckets)
        assert bucket_seconds + 600 <= inputs["step-timeout-minutes"] * 60, job_id
