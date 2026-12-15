import importlib.util
import os
import select
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from itertools import pairwise
from pathlib import Path
from textwrap import dedent

import pytest
import yaml
from gpu_pin import GPU_EVENT_GUARD

pytestmark = pytest.mark.core
ROOT = Path(__file__).resolve().parents[3]
JOB = "official-nativepython"
WATCHDOG = ROOT / "script/ci/bucket_watchdog.py"


def test_scope_and_required_gate():
    jobs = yaml.safe_load((ROOT / ".github/workflows/main.yaml").read_text())["jobs"]
    job = jobs[f"core-{JOB}"]
    assert job["needs"] == ["changes", "core-unit"]
    assert " ".join(job["if"].split()) == (
        f"needs.changes.outputs.core == 'true' && {GPU_EVENT_GUARD}"
    )
    assert f"core-{JOB}" in jobs["gate"]["needs"]


def test_gpu_workflow_uploads_results_even_on_failure():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci-official-native-python.yaml").read_text()
    )
    assert set(workflow[True]) == {"workflow_call", "workflow_dispatch"}
    assert "concurrency" not in workflow
    job = workflow["jobs"][f"core-{JOB}"]
    assert "/gpu-self-hosted.yml@" in job["uses"]
    assert job["with"]["artifact-when"] == "always"
    assert job["with"]["artifact-path"] == f"artifacts/{JOB}"
    assert job["with"]["reap-container-filter"].startswith(
        "label=com.docker.compose.project=isaac-official-nativepython-"
    )


def test_gpu_workflow_step_timeout_leaves_time_for_artifacts():
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci-official-native-python.yaml").read_text()
    )
    inputs = workflow["jobs"][f"core-{JOB}"]["with"]
    assert inputs["timeout-minutes"] == 60
    assert 55 <= inputs["step-timeout-minutes"] < inputs["timeout-minutes"]


@pytest.fixture(scope="module")
def watchdog():
    spec = importlib.util.spec_from_file_location("bucket_watchdog", WATCHDOG)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_watchdog_default_case_timeout(watchdog):
    workflow = yaml.safe_load(
        (ROOT / ".github/workflows/ci-official-native-python.yaml").read_text()
    )
    inputs = workflow["jobs"][f"core-{JOB}"]["with"]
    timeout = watchdog.DEFAULT_CASE_TIMEOUT_SECONDS
    assert timeout == 1500
    assert 2 * 712 <= timeout < inputs["step-timeout-minutes"] * 60


def test_guide_states_watchdog_default_timeout(watchdog):
    text = (ROOT / "doc/test/TEST.md").read_text(encoding="utf-8")
    assert any(
        f"{watchdog.DEFAULT_CASE_TIMEOUT_SECONDS} seconds" in paragraph
        and "`CASE_TIMEOUT_SECONDS`" in paragraph
        for paragraph in text.split("\n\n")
    )


@pytest.mark.parametrize("case_status", [0, 23])
def test_watchdog_streams_output_before_case_exit(tmp_path, case_status):
    case = tmp_path / "case.py"
    case.write_text(
        "import sys\n"
        "print('ready', flush=True)\n"
        "if input() != 'finish':\n"
        "    sys.exit(1)\n"
        f"sys.exit({case_status})\n"
    )
    runner = tmp_path / "run_tests.py"
    runner.write_text(dedent("""\
        import subprocess
        import sys

        try:
            subprocess.run([sys.executable, sys.argv[1]], check=True)
        except subprocess.CalledProcessError as failure:
            sys.exit(failure.returncode)
        """))
    with subprocess.Popen(
        [sys.executable, WATCHDOG, runner, case],
        env={**os.environ, "CASE_TIMEOUT_SECONDS": "20"},
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    ) as bucket:
        readable, _, _ = select.select([bucket.stdout], [], [], 10)
        assert readable, "case output did not arrive while the case waited for input"
        assert bucket.stdout.readline() == "ready\n"
        bucket.communicate(input="finish\n", timeout=10)
        assert bucket.returncode == case_status


def test_watchdog_times_out_one_case_and_finishes_bucket(tmp_path):
    runner = tmp_path / "run_tests.py"
    report = tmp_path / "testing.xml"
    runner.write_text(dedent("""\
        from pathlib import Path
        import subprocess
        import sys
        import xml.etree.ElementTree as ET

        if __name__ == "__main__":
            assert sys.argv == [__file__, "--output", str(Path.cwd() / "testing.xml")]
            suite = ET.Element("testsuite")
            cases = [
                ("hung", "echo $$ > hung.pid; sleep 60 & echo $! > sleep.pid; wait"),
                ("quick", "echo passed > quick.result"),
            ]
            for name, command in cases:
                case = ET.SubElement(suite, "testcase", name=name)
                try:
                    subprocess.run(["sh", "-c", command], check=True)
                except Exception as exc:
                    ET.SubElement(case, "failure", type=type(exc).__name__)
            ET.ElementTree(suite).write(sys.argv[2])
            sys.exit(17)
        """))

    start = time.monotonic()
    try:
        result = subprocess.run(
            [sys.executable, WATCHDOG, runner, "--output", report], cwd=tmp_path,
            env={**os.environ, "CASE_TIMEOUT_SECONDS": "1"},
            capture_output=True, text=True, timeout=20, check=False,
        )
    except subprocess.TimeoutExpired:
        for pid_file in tmp_path.glob("*.pid"):
            try:
                os.kill(int(pid_file.read_text()), signal.SIGKILL)
            except ProcessLookupError:
                pass
        raise

    assert time.monotonic() - start < 20
    assert result.returncode == 17, result.stdout + result.stderr
    suite = ET.parse(report).getroot()
    failure = suite.find("testcase[@name='hung']/failure")
    assert failure is not None and failure.get("type") == "TimeoutExpired"
    quick = suite.find("testcase[@name='quick']")
    assert quick is not None and quick.find("failure") is None
    assert (tmp_path / "quick.result").read_text().strip() == "passed"
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "hung.pid").read_text()), 0)


@pytest.mark.parametrize(
    "failures, count, bucket_rc, livestream_rc, jetbot_rc, driver_marker, expected",
    [
        (0, 41, 0, 0, 0, "1", 0),
        (1, 41, 0, 0, 0, "1", 1),
        (0, 40, 0, 0, 0, "1", 1),
        (0, 41, 17, 0, 0, "1", 17),
        (0, 41, 0, 23, 0, "1", 23),
        (0, 41, 0, 0, 37, "1", 37),
        (0, 0, 0, 0, 0, "1", 1),
        (0, 41, 0, 0, 0, "None", 1),
    ],
)
def test_container_suite_and_examples(
    tmp_path, failures, count, bucket_rc, livestream_rc, jetbot_rc, driver_marker, expected
):
    sim = tmp_path / "sim"
    scripts = sim / "tests"
    scripts.mkdir(parents=True)
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    log = tmp_path / "calls"
    runner = sim / "run_tests.py"
    runner.write_text(
        "import sys\nfrom pathlib import Path\n"
        "assert Path.cwd() != Path(__file__).resolve().parent\n"
        "Path('_out_motion_blur_probe').mkdir()\n"
        "assert sys.argv[1:5] == ['--suite', 'nativepythontests', '--bucket', 'testing']\n"
        "assert sys.argv[5] == '--output'\n"
        f"report = '<testsuite name=\"nativepythontests.testing\" tests=\"{count}\" "
        f"failures=\"{failures}\" errors=\"0\">'\n"
        f"report += '<testcase/>' * {count} + '</testsuite>'\n"
        f"Path(sys.argv[6]).write_text(report if {count} else '')\n"
        f"sys.exit({bucket_rc})\n"
    )
    examples = [
        ("simulation_app.livestream", livestream_rc),
        ("simulation_app.hello_world", 0),
        ("robot.wheeled_robots.examples.jetbot_differential_move", jetbot_rc),
    ]
    for example, status in examples:
        path = scripts / f"tests-nativepython-isaacsim.{example}.sh"
        path.write_text(f'echo {example} | tee -a "$CALL_LOG"\nexit {status}\n')
    python_sh = sim / "python.sh"
    python_sh.write_text(
        "#!/bin/bash\nset -eu\n"
        'test "$1" = /workspace/test/integration/pytest/_kit_extra_args_runner.py\n'
        'test "$2 $3 $4" = "--script-dir /workspace/framework --usd-path"\n'
        'test -s "$5"\n'
        'python3 - "$ISAAC_CONFIG" <<\'PY\'\n'
        'import sys, tomllib\n'
        'with open(sys.argv[1], "rb") as f:\n'
        '    assert tomllib.load(f)["kit"]["extra_args"] == ["--/app/isaac_test/marker=1"]\n'
        'PY\n'
        f'echo "[MARKER] {driver_marker}"\n'
    )
    python_sh.chmod(0o755)
    python3 = tmp_path / "python3"
    python3.write_text(
        '#!/bin/bash\nif [[ "$1" == /tmp/bucket_watchdog.py ]]; then\n'
        '  shift\n  set -- "$TEST_WATCHDOG" "$@"\nfi\n'
        'exec "$TEST_PYTHON" "$@"\n'
    )
    python3.chmod(0o755)
    result = subprocess.run(
        ["bash", ROOT / "script/ci/nativepython_in_container.sh", sim, artifacts],
        env={**os.environ, "CALL_LOG": str(log), "PATH": f"{tmp_path}:{os.environ['PATH']}",
             "TEST_WATCHDOG": str(WATCHDOG), "TEST_PYTHON": sys.executable},
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == expected, result.stdout + result.stderr
    assert log.read_text().splitlines() == [example for example, _ in examples]
    assert (artifacts / "testing.xml").is_file()
    assert f"[MARKER] {driver_marker}" in (artifacts / "driver.log").read_text().splitlines()
    for example, status in examples:
        sample = example.rsplit(".", 1)[1]
        assert (artifacts / f"{sample}.log").read_text().strip() == example
        assert f"{sample}: exit {status}" in result.stdout.splitlines()


def test_docker_mounts_and_network(tmp_path):
    docker = tmp_path / "docker"
    log = tmp_path / "docker-args"
    docker.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$DOCKER_ARGS"\n')
    docker.chmod(0o755)
    (tmp_path / ".env.generated").write_text("DOCKER_HUB_USER=example\nIMAGE_NAME=isaac\n")
    result = subprocess.run(
        ["bash", ROOT / "script/ci/official_nativepython.sh"], cwd=tmp_path,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}",
             "DOCKER_ARGS": str(log), "BASELINE_PROJECT": "isaac-official-nativepython-1-1"},
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    jetbot_log = tmp_path / "artifacts" / JOB / "jetbot_differential_move.log"
    assert jetbot_log.is_file() and jetbot_log.stat().st_mode & 0o666 == 0o666
    args = log.read_text().splitlines()
    assert args[args.index("--network") + 1] == "bridge"
    assert "/isaac-sim/_testoutput:mode=1777" in args
    assert "com.docker.compose.project=isaac-official-nativepython-1-1" in args
    assert "example/isaac:headless" in args
    assert args[args.index("--gpus") + 1] == "all"
    assert f"{tmp_path}/artifacts/{JOB}:/artifacts" in args
    assert f"{tmp_path}/framework:/workspace/framework:ro" in args
    assert ("-v", f"{tmp_path}/config/config.toml:/workspace/config/config.toml:ro") in pairwise(args)
    watchdog_mount = f"{tmp_path}/script/ci/bucket_watchdog.py:/tmp/bucket_watchdog.py:ro"
    assert ("-v", watchdog_mount) in pairwise(args)
    probe = "test/integration/pytest/_kit_extra_args_runner.py"
    assert f"{tmp_path}/{probe}:/workspace/{probe}:ro" in args
