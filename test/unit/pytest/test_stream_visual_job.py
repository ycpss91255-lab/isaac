import errno
import json
import os
import re
import runpy
import shutil
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

pytestmark = pytest.mark.stream

_ROOT = Path(__file__).resolve().parents[3]
_JOB = Path("script/ci/stream_visual_e2e_job.sh")
_LOOPBACK = ".".join(str(part) for part in (127, 0, 0, 1))
_VIEWER = "test/viewer:local"
_BROWSER = "mcr.microsoft.com/playwright:v1.62.1-noble"
_ARTIFACTS = Path("artifacts/stream-visual-e2e")

_DOCKER = r"""
if [[ "$1" == compose ]]; then
    printf 'docker %s profiles=%s\n' "$*" "${COMPOSE_PROFILES:-}" >> "$CALLS"
else
    printf 'docker %s\n' "$*" >> "$CALLS"
fi
case "$1" in
    compose)
        [[ " $* " != *" ps -q stream "* ]] || echo fake-stream
        ;;
    inspect)
        if [[ "$*" == *RestartCount* ]]; then echo "true 0"; else echo true; fi
        ;;
    exec)
        if [[ "$*" == *runheadless-host-config.sh* ]]; then
            for ((i=1; i<=$#; i++)); do
                if [[ "${!i}" == --config ]]; then j=$((i+1)); settings="${!j}"; break; fi
            done
            echo "stream settings: $(sed -n 's/^signal_port *= *//p' "$settings") $(sed -n 's/^media_port *= *//p' "$settings") $(sed -n 's/^serve_port *= *//p' "$settings")" >> "$CALLS"
            echo "kit http port: $(sed -n 's|.*omni.services.transport.server.http/port=\([0-9]*\).*|\1|p' "$settings")" >> "$CALLS"
            if [[ "$*" =~ /isaac-sim/kit/logs/([a-zA-Z0-9._-]+\.log) ]]; then
                cat "$KIT" > "isaac-sim/kit/logs/${BASH_REMATCH[1]}"
            fi
        fi
        ;;
    logs) cat "$KIT" ;;
    run)
        if [[ " $* " == *" --entrypoint python3 "* && "${!#}" == /probe/ports.py ]]; then
            if [[ "$CASE" == preflight-failure ]]; then exit 23; fi
            probe_env=()
            while (( $# )); do
                case "$1" in
                    -e)
                        shift
                        if [[ -v "$1" ]]; then probe_env+=("$1=${!1}"); fi
                        ;;
                    -v)
                        shift
                        if [[ "$1" == *:/probe:ro ]]; then probe_dir="${1%:/probe:ro}"; fi
                        ;;
                esac
                shift
            done
            exec env -i "${probe_env[@]}" "$REAL_PYTHON" "${probe_dir:?missing /probe mount}/ports.py"
        elif [[ " $* " == *" --entrypoint curl "* ]]; then
            exit 0
        elif [[ "$*" == *mcr.microsoft.com/playwright:* ]]; then
            if [[ "$CASE" == terminate ]]; then kill -TERM 0; fi
            for arg do
                case "$arg" in *:/out|*:/out:rw) out="${arg%:/out*}" ;; esac
            done
            mkdir -p "${out:?browser must mount its output directory}"
            if [[ "$CASE" == bad-frame ]]; then
                echo '{"pass":false}' > "$out/result.json"
                echo trace-from-browser > "$out/trace.zip"
                echo screenshot-from-browser > "$out/frame.png"
                exit 1
            fi
            echo '{"pass":true}' > "$out/result.json"
            echo png-from-browser > "$out/frame.png"
        else
            echo fake-viewer
        fi
        ;;
esac
"""


def _stub(path, body):
    path.write_text("#!/usr/bin/env bash\nset -eu\n" + body + "\n")
    path.chmod(0o755)


@pytest.fixture
def run_job(tmp_path):
    def run(run_id=17301, attempt=1, case="good", stale=(), **overrides):
        assert (_ROOT / _JOB).is_file(), "missing stream visual GPU job entry point"
        root = tmp_path / f"{run_id}-{attempt}-{case}"
        shutil.copytree(_ROOT / "script/ci", root / "script/ci")
        shutil.copy(_ROOT / "script/owv_image.sh", root / "script")
        bin_dir = root / "bin"
        bin_dir.mkdir()
        _stub(root / "script/setup.sh", """
echo "setup $*" >> "$CALLS"
printf 'IMAGE_NAME=isaac\nUSER_NAME=alice\nPROJECT_NAME=alice-isaac\nWS_PATH=/wrong\n' > .env.generated
echo 'name: ${PROJECT_NAME}' > compose.yaml
""")
        _stub(root / "script/build.sh", 'echo "build $* shared=${ISAAC_ALLOW_SHARED_IDENTITY:-}" >> "$CALLS"')
        _stub(root / "script/run.sh", """
source .env.generated
echo "up $* project=$PROJECT_NAME" >> "$CALLS"
test "$WS_PATH" = "$GITHUB_WORKSPACE" && test -w isaac-sim/kit/logs
""")
        _stub(bin_dir / "docker", _DOCKER)
        for tool in ("python3", "curl"):
            _stub(bin_dir / tool, 'echo "direct probe: ${0##*/} $*" | tee -a "$CALLS" >&2\nexit 97')
        kit = root / "fake-kit-stdout"
        markers = ["kit-output-from-this-run", "Started primary stream server", "App is loaded."]
        if case != "timeout":
            markers.append("[SBF] scene ready")
        kit.write_text("\n".join(markers) + "\n")
        for name in stale:
            (root / _ARTIFACTS / name).parent.mkdir(parents=True, exist_ok=True)
            (root / _ARTIFACTS / name).write_text("stale from an earlier attempt\n")
        calls = root / "calls"
        calls.touch()
        env = dict(PATH=f"{bin_dir}:{os.environ['PATH']}", HOME=str(root),
                   DOCKER_HOST="unix:///nonexistent-visual-test.sock",
                   OWV_IMAGE=_VIEWER, CALLS=str(calls), CASE=case, KIT=str(kit), REAL_PYTHON=sys.executable, GITHUB_WORKSPACE=str(root),
                   GITHUB_SHA="a" * 40, GITHUB_RUN_ID=str(run_id), GITHUB_RUN_ATTEMPT=str(attempt),
                   SMOKE_TIMEOUT="1", SMOKE_POLL="1", **overrides)
        result = subprocess.run(["bash", str(_JOB)], cwd=root, env=env, timeout=12, start_new_session=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        return result, calls.read_text().splitlines(), root / _ARTIFACTS
    return run


def _one(lines, prefix, contains=""):
    found = [line for line in lines if line.startswith(prefix) and contains in line]
    assert len(found) == 1, (prefix, contains, lines)
    return found[0]


def _value(line, key):
    match = re.search(r"(?:^|\s)" + re.escape(key) + r"(\S+)", line)
    assert match, (key, line)
    return match[1]


def _ports(lines):
    viewer = _one(lines, "docker run -d ", _VIEWER)
    return int(_value(viewer, "SIGNALING_PORT=")), int(_value(viewer, "SERVE_PORT="))


def _check_cleanup(lines):
    project = _value(_one(lines, "up "), "project=")
    down = _one(lines, "docker compose ", " down ")
    assert f"-p {project} " in down and "--remove-orphans" in down
    assert any(profile in down.split() for profile in ("profiles=*", "profiles=stream")) or (
        "--profile stream " in down or "--profile * " in down
    ), "profile-blind compose down leaves the producer running"
    assert f"-p {project} " in _one(lines, "docker compose ", " ps -q stream")
    for launch in (_one(lines, "docker run -d ", _VIEWER), _one(lines, "docker run ", _BROWSER)):
        name = _value(launch, "--name ")
        assert name.startswith(project + "-")
        assert any(line.startswith("docker rm -f ") and name in line.split()
                   for line in lines[lines.index(launch) + 1:]), (name, lines)
    assert lines.index(down) > lines.index(_one(lines, "docker run ", _BROWSER))
    return project


def test_job_uses_gpu_lib_and_tier_a_stream_bringup(run_job):
    result, lines, artifacts = run_job()
    assert result.returncode == 0, result.stdout
    assert "gpu_job_lib.sh" in (_ROOT / _JOB).read_text()
    assert lines.index("setup apply") < lines.index("build -t stream shared=1")
    assert lines.index("build -t stream shared=1") < lines.index(_one(lines, "up -t stream -d"))
    producer = _one(lines, "docker exec ", "runheadless-host-config.sh")
    assert "fake-stream" in producer and "--exec" in producer and "min_scene.py" in producer
    viewer = _one(lines, "docker run -d ", _VIEWER)
    assert " -e VIEWER_UI_MODE=stream-only " in viewer
    assert _value(viewer, "SIGNALING_SERVER=") == _LOOPBACK
    signal, serve = _ports(lines)
    assert 0 < signal <= 65535 and 0 < serve <= 65535 and signal != serve
    assert "--config" in producer.split()
    media = _value(viewer, "MEDIA_PORT=")
    assert f"stream settings: {signal} {media} {serve}" in lines
    http = int(next(l for l in lines if l.startswith("kit http port: ")).split(": ")[1])
    assert 0 < http <= 65535 and len({signal, int(media), serve, http}) == 4
    browser = _one(lines, "docker run ", _BROWSER)
    assert _value(browser, "BASE_URL=") == f"http://{_LOOPBACK}:{serve}"
    assert "probe.mjs" in browser
    assert (artifacts / "result.json").is_file() and (artifacts / "frame.png").is_file()
    _check_cleanup(lines)


def test_port_selection_and_viewer_readiness_use_the_daemons_host_network(run_job):
    result, lines, _ = run_job()
    assert not any(line.startswith("direct probe:") for line in lines), lines
    assert result.returncode == 0, result.stdout
    prefix = "docker run --rm --network host "
    select = _one(lines, prefix, f"--entrypoint python3 {_VIEWER} /probe/ports.py")
    for name in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "STREAM_PORT_SEED"):
        assert f" -e {name} " in select
    _, serve = _ports(lines)
    ready = _one(lines, prefix, f"--entrypoint curl {_VIEWER} -fsS --max-time 2 http://{_LOOPBACK}:{serve}")
    assert lines.index(select) < lines.index(_one(lines, "up "))
    assert lines.index(_one(lines, "docker run -d ", _VIEWER)) < lines.index(ready)
    assert lines.index(ready) < lines.index(_one(lines, "docker run ", _BROWSER))


def test_ports_and_resource_names_are_per_run(run_job):
    projects = []
    ports = []
    for run_id, attempt in ((17301, 1), (17302, 1), (17301, 2)):
        result, lines, _ = run_job(run_id, attempt)
        assert result.returncode == 0, result.stdout
        project = _check_cleanup(lines)
        assert project.endswith(f"-{run_id}-{attempt}")
        projects.append(project)
        ports.append(_ports(lines))
    assert len(set(projects)) == 3
    prefixes = {p.rsplit("-", 2)[0] for p in projects}
    assert len(prefixes) == 1 and prefixes.pop().startswith("isaac-")
    assert ports[0][0] != ports[1][0], "signal port cannot be a fixed 49100"
    assert ports[0][1] != ports[1][1], "viewer port must also change between runs"


def test_attestation_exists_even_when_port_preflight_fails_before_probe(run_job):
    result, lines, artifacts = run_job(86201, 2, case="preflight-failure")
    assert result.returncode == 23, result.stdout
    assert not any(_BROWSER in line for line in lines)
    assert json.loads((artifacts / "attestation.json").read_text()) == {
        "sha": "a" * 40, "run_id": "86201", "run_attempt": "2",
    }


def test_stale_output_from_an_earlier_attempt_is_cleared_before_attestation(run_job):
    stale = ("result.json", "video_frame.png", ".hidden", "sub/old.log")
    result, _, artifacts = run_job(86201, 2, case="preflight-failure", stale=stale)
    assert result.returncode == 23, result.stdout
    assert [p.name for p in artifacts.iterdir() if p.name != "kit.log"] == ["attestation.json"]


def test_real_attestation_round_trips_through_the_verifier(run_job, tmp_path):
    _, _, artifacts = run_job(86201, 2, case="preflight-failure")
    fixture = _ROOT / "test/fixtures/stream_visual_evidence"
    evidence = tmp_path / "round-trip"
    evidence.mkdir()
    shutil.copy(artifacts / "attestation.json", evidence)
    for name in ("result.json", "video_frame.png"):
        shutil.copy(fixture / name, evidence)
    verify = runpy.run_path(str(_ROOT / "script/ci/verify_stream_evidence.py"))["verify"]
    assert verify(evidence, "a" * 40, "86201", "2") == []
    assert verify(evidence, "a" * 40, "86201") == []


def test_browser_failure_reaches_ci_with_all_evidence_and_teardown(run_job):
    result, lines, artifacts = run_job(case="bad-frame")
    assert result.returncode != 0
    _check_cleanup(lines)
    assert any("kit-output-from-this-run" in p.read_text() for p in artifacts.glob("*.log"))
    assert (artifacts / "trace.zip").read_text().strip() == "trace-from-browser"
    assert (artifacts / "frame.png").read_text().strip() == "screenshot-from-browser"
    assert (artifacts / "result.json").read_text().strip() == '{"pass":false}'


def test_term_during_probe_removes_viewer_browser_and_compose_project(run_job):
    result, lines, _ = run_job(case="terminate")
    assert result.returncode != 0
    _check_cleanup(lines)


def test_scene_timeout_preserves_current_kit_log_and_stops_before_probe(run_job):
    result, lines, artifacts = run_job(case="timeout")
    assert result.returncode != 0
    _one(lines, "docker exec ", "runheadless-host-config.sh")
    assert not any(_BROWSER in line for line in lines)
    project = _value(_one(lines, "up "), "project=")
    assert f"-p {project} " in _one(lines, "docker compose ", " down ")
    assert any("kit-output-from-this-run" in p.read_text() for p in artifacts.glob("*.log"))


@contextmanager
def _occupied(port, kind):
    with socket.socket(socket.AF_INET, kind) as sock:
        try:
            sock.bind(("0.0.0.0", port))
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
        else:
            if kind == socket.SOCK_STREAM:
                sock.listen()
        yield


def test_occupied_signal_port_is_reselected_before_bringup(run_job):
    result, lines, _ = run_job()
    assert result.returncode == 0, result.stdout
    port = _ports(lines)[0]
    with _occupied(port, socket.SOCK_STREAM):
        result, lines, _ = run_job(case="occupied")
    assert result.returncode == 0, result.stdout
    assert _ports(lines)[0] != port


def test_port_preflight_handles_both_protocols_on_the_same_candidate():
    helper = _ROOT / "script/ci/visual_e2e/ports.py"
    assert helper.is_file(), "missing visual job port preflight"
    available = runpy.run_path(str(helper))["port_available"]
    for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
        with socket.socket(socket.AF_INET, kind) as sock:
            sock.bind(("0.0.0.0", 0))
            if kind == socket.SOCK_STREAM:
                sock.listen()
            assert not available(sock.getsockname()[1])


def test_visual_driver_leaves_stream_port_arguments_to_wrapper():
    driver = (_ROOT / "script/ci/stream_visual_e2e.sh").read_text()
    assert "/signalPort" not in driver
    assert "/streamPort" not in driver


def test_visual_and_smoke_drivers_share_viewer_image_default():
    for script in ("stream_visual_e2e.sh", "stream_smoke.sh"):
        source = (_ROOT / "script/ci" / script).read_text()
        assert "ycpss91255-docker/" not in source
        assert "script/owv_image.sh" in source
        assert 'viewer_image="${SMOKE_VIEWER_IMAGE:-${OWV_IMAGE}}"' in source


def test_visual_driver_shares_one_playwright_version():
    ci = _ROOT / "script/ci"
    driver = ci / "stream_visual_e2e.sh"
    assert driver.is_file(), "missing visual stream driver"
    sources = [driver, _ROOT / _JOB, *(ci / "visual_e2e").rglob("*")]
    versions = sum(p.read_text().count("1.62.1") for p in sources
                   if p.suffix in {".sh", ".mjs", ".py"} and p.is_file())
    assert versions <= 1, "derive the image and npm version from the same pin"


def test_every_stream_job_seeds_ports_with_its_own_project(run_job):
    ports_module = runpy.run_path(str(_ROOT / "script/ci/visual_e2e/ports.py"))
    readme = (_ROOT / "script/ci/stream_readme_acceptance.sh").read_text()
    visual = (_ROOT / "script/ci/stream_visual_e2e.sh").read_text()
    assert "STREAM_PORT_SEED" in readme and "STREAM_PORT_SEED" in visual
    assert re.search(r'STREAM_PORT_SEED="?\$project', readme)
    assert re.search(r'STREAM_PORT_SEED="?\$\{?project', visual)
    assert "-e STREAM_PORT_SEED" in readme and "-e STREAM_PORT_SEED" in visual
    selected = []
    for seed in ("isaac-streamreadme-9-1", "isaac-visual-9-1"):
        os.environ.update(GITHUB_RUN_ID="9", GITHUB_RUN_ATTEMPT="1", STREAM_PORT_SEED=seed)
        selected.append(set(ports_module["select_ports"]()))
    assert not selected[0] & selected[1]
