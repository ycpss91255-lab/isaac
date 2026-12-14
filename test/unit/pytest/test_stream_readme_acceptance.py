import os
import re
import runpy
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

pytestmark = pytest.mark.stream

_ROOT = Path(__file__).resolve().parents[3]
_JOB = "stream-readme-acceptance"
_SCRIPT = _ROOT / "script/ci/stream_readme_acceptance.sh"
_HELPER = _SCRIPT.with_suffix(".py")


@pytest.fixture(scope="module")
def jobs():
    return yaml.safe_load((_ROOT / ".github/workflows/main.yaml").read_text())["jobs"]


def test_gpu_job_runs_the_acceptance_script_and_keeps_success_evidence(jobs):
    job = jobs[_JOB]
    assert job["uses"] == jobs["headless-readme-acceptance"]["uses"]
    inputs = job["with"]
    assert inputs["run-script"] == "bash script/ci/stream_readme_acceptance.sh"
    assert inputs["artifact-name"]
    assert inputs["artifact-path"].strip()
    assert inputs["artifact-when"] == "always"
    assert inputs["reap-container-filter"] == (
        "label=com.docker.compose.project=isaac-streamreadme-"
        "${{ github.run_id }}-${{ github.run_attempt }}"
    )


def test_job_runs_on_stream_pushes_and_full_releases_but_not_prs(jobs):
    job = jobs[_JOB]
    expected = jobs["headless-readme-acceptance"]["if"].replace(
        "outputs.headless", "outputs.stream"
    )
    assert " ".join(job["if"].split()) == " ".join(expected.split())
    assert set(job["needs"]) == {"changes", "stream-unit"}
    assert _JOB in jobs["gate"]["needs"]


def test_full_release_gate_detects_missing_acceptance_result(jobs):
    evaluate = runpy.run_path(str(_ROOT / "script/ci/gate_result.py"))["evaluate"]
    needs = {name: {"result": "success"} for name in jobs["gate"]["needs"]}
    needs["changes"]["outputs"] = {"release_lane": "full"}
    needs[_JOB] = {"result": "success"}
    assert evaluate(needs)[0]
    del needs[_JOB]
    ok, lines = evaluate(needs)
    assert not ok and any(_JOB in line for line in lines)


@pytest.mark.parametrize("path", [_SCRIPT, _HELPER], ids=["driver", "helper"])
def test_acceptance_changes_select_only_stream_and_docs(path):
    select = runpy.run_path(str(_ROOT / "script/ci/changed_groups.py"))["select"]
    assert select("pull_request", [path.relative_to(_ROOT).as_posix()]) == ["stream", "docs"]


def test_acceptance_driver_and_helper_keep_the_public_launch_path():
    for path in (_SCRIPT, _HELPER):
        code = "\n".join(line for line in path.read_text().splitlines()
                         if not line.lstrip().startswith("#"))
        for bypass in ("script/run.sh", "docker compose", "ISAAC_SKIP_STREAM_POST_RUN"):
            assert bypass not in code, path


@pytest.mark.parametrize("mode", ["normal-busy", "fallback"])
@pytest.mark.parametrize("advertised_port", [5173, 43795],
                         ids=["other-than-configured", "configured"])
def test_busy_modes_require_a_port_other_than_the_configured_port(tmp_path, mode, advertised_port):
    # The configured serve port is 43795. Only that port is forbidden in busy modes.
    viewer_url = runpy.run_path(str(_HELPER))["viewer_url"]
    url = f"http://localhost:{advertised_port}"
    log = tmp_path / "normal.log"
    log.write_text(f"Viewer: {url}\n")
    if advertised_port == 43795:
        with pytest.raises(ValueError, match="Unexpected viewer port"):
            viewer_url(log, os.getpid(), mode, 43795)
    else:
        assert viewer_url(log, os.getpid(), mode, 43795) == url


def test_normal_launch_accepts_the_configured_serve_port(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(_HELPER.parent))
    import stream_readme_acceptance as helper

    probe = Mock()
    monkeypatch.setattr(helper, "normal_launch_mode", probe)
    url = "http://192.0.2.17:43795"
    log = tmp_path / "normal.log"
    log.write_text(f"Viewer: {url}\n")
    assert helper.viewer_url(log, os.getpid(), "normal", 43795) == url
    probe.assert_not_called()


def test_normal_launch_accepts_an_advertised_dynamic_port_when_the_configured_port_is_busy(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.syspath_prepend(str(_HELPER.parent))
    import stream_readme_acceptance as helper

    probe = Mock(return_value="normal-busy")
    monkeypatch.setattr(helper, "normal_launch_mode", probe)
    url = "http://localhost:39783"
    log = tmp_path / "normal.log"
    log.write_text(f"Viewer: {url}\n")
    # The viewer may pick its own port when serve cannot bind the configured one.
    assert helper.viewer_url(log, os.getpid(), "normal", 43795) == url
    probe.assert_called_once_with(43795)
    assert "recheck: normal-busy" in capsys.readouterr().err


def test_normal_launch_rejects_an_advertised_port_when_the_configured_port_is_free(
    tmp_path, monkeypatch, capsys
):
    # host.yaml says serve is 43795 and nothing holds it, yet the viewer announced 5173:
    # the configured port was ignored, so the acceptance must not pass.
    monkeypatch.syspath_prepend(str(_HELPER.parent))
    import stream_readme_acceptance as helper

    probe = Mock(return_value="normal")
    monkeypatch.setattr(helper, "normal_launch_mode", probe)
    log = tmp_path / "normal.log"
    log.write_text("Viewer: http://localhost:5173\n")
    with pytest.raises(ValueError, match="Unexpected viewer port for normal launch"):
        helper.viewer_url(log, os.getpid(), "normal", 43795)
    probe.assert_called_once_with(43795)
    assert "recheck: normal" in capsys.readouterr().err


def _readme_commands():
    readme = (_ROOT / "README.md").read_text()

    def commands(heading):
        section = readme.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]
        return [line for block in re.findall(r"```bash\n(.*?)```", section, re.S)
                for line in block.splitlines() if line.startswith("just ")]

    setup = commands("Quick start (headless)")[:2]
    stream = commands("WebRTC streaming")
    assert setup == ["just setup slug", "just docker setup apply"]
    assert stream == ["just docker build -t stream", "just run stream"]
    return setup + stream


# Emulate the external programs so hosted tests can observe both launches without
# a daemon, a GPU, a network request, or reserving the runner's serve port.
_JUST = r"""
echo "just $*" >> "$CALLS"
case "$*" in
  "setup slug") echo checkout-slug > "$STATE/project" ;;
  "docker setup set --local project.name "*) echo "${!#}" > "$STATE/project" ;;
  "docker setup apply") echo "PROJECT_NAME=$(cat "$STATE/project")" > .env.generated ;;
  "run stream")
    source .env.generated
    echo "launch $PROJECT_NAME" >> "$CALLS"
    port="$EXPECTED_PORT"
    host=192.0.2.17
    if [[ "$CASE" == busy-* || "$CASE" == ignored-config ]]; then port=49122; fi
    if [[ -e "$STATE/busy" || ( "$CASE" == busy-* && -e "$STATE/session" ) ]]; then
      touch "$STATE/second"
      # Even a different URL is stale if it still advertises the configured port.
      host=192.0.2.18
      port=49123
      if [[ "$CASE" == *stale-port ]]; then port="$EXPECTED_PORT"; fi
    fi
    echo "$$" > "$STATE/session"
    echo "advertised $port" >> "$CALLS"
    echo "Accepting connections at http://localhost:$EXPECTED_PORT"
    if [[ "$CASE" == missing-url ]]; then
      echo "Viewer: unavailable"
      exit 0
    fi
    echo "Viewer: http://$host:$port"
    echo "Kit listening at http://localhost:8000"
    # The README launch stays in the foreground until stopped.
    for ((i=0; i<200; i++)); do
      [[ "$(cat "$STATE/session")" == "$$" ]] || exit 0
      sleep 0.05
    done
    exit 1 ;;
  "docker stop")
    echo stopped > "$STATE/session"
    if [[ -e "$STATE/second" ]]; then touch "$STATE/final-stop"; fi ;;
esac
"""

_CURL = r"""
case "$*" in
  *just.systems/install.sh*) exit 0 ;;  # The pinned just stand-in is already on PATH.
esac
url=
for arg do
  case "$arg" in http://*) url="$arg" ;; esac
done
test -n "$url"
status=200
if [[ "$CASE" == "http-201-${url##*:}" && ! -e "$STATE/replied-201" ]]; then
  touch "$STATE/replied-201"
  status=201
fi
echo "http $status $url" >> "$CALLS"
kill -0 "$(cat "$STATE/session")"
if [[ "$CASE" == session-dies-after-http && ! -e "$STATE/second" ]]; then
  end-session
fi
# curl -f also succeeds for 201. Only a caller requesting the status sees it.
case "$*" in *'%{http_code}'*|*'%{response_code}'*) echo "$status" ;; esac
"""

_NODE = r"""
[[ "$#" == 1 ]]
cmp -- "$1" "$GITHUB_WORKSPACE/script/ci/visual_e2e/probe.mjs"
echo "browser $VISUAL_E2E_REQUIRE_RED $BASE_URL" >> "$CALLS"
status=0
case "$CASE" in
  probe-error) status=37 ;;
  black-frame)
    echo captured-video > "$OUT_DIR/video_frame.png"
    echo '{"pass":false}' > "$OUT_DIR/result.json"
    status=1 ;;
  *)
    echo captured-video > "$OUT_DIR/video_frame.png"
    echo '{"pass":true}' > "$OUT_DIR/result.json" ;;
esac
echo "node $1 exit $status" >> "$CALLS"
exit "$status"
"""

_DOCKER = r"""
require_reap_label() {
  local label="com.docker.compose.project=isaac-streamreadme-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
  case " $* " in
    *" --label $label "*|*" --label=$label "*|*" -l $label "*) ;;
    *) echo "Container missing the runner's reap label: $*" >&2; exit 1 ;;
  esac
}
case "$1" in
  logs) echo "stub $2 logs" ;;
  ps)
    case " $* " in
      *" --format "*) if [[ -e "$STATE/session" ]]; then echo viewer-ctr; fi; exit 0 ;;
    esac
    echo "docker $*" >> "$CALLS"
    if [[ "$CASE" == ps-failed && -e "$STATE/final-stop" ]]; then
      echo "project inspection failed" >> "$CALLS"
      exit 1
    fi
    if [[ -e "$STATE/busy" ]]; then echo fake-listener; fi
    if [[ "$CASE" == leftover && -e "$STATE/final-stop" ]]; then
      echo "remaining project container" >> "$CALLS"
      echo deadbeef
    fi ;;
  rm|stop|kill)
    echo "docker $*" >> "$CALLS"
    if [[ -f "$STATE/busy" ]]; then
      for arg do
        if [[ "$arg" == fake-listener || "$arg" == "$(cat "$STATE/busy")" ]]; then
          rm "$STATE/busy"
          break
        fi
      done
    fi ;;
  run)
    require_reap_label "$@"
    case "$*" in
      *" mcr.microsoft.com/playwright:"*)
        echo "start playwright" >> "$CALLS"
        kill -0 "$(cat "$STATE/session")"
        if [[ "$CASE" == session-dies-before-stop ]]; then end-session; fi
        while [[ "$1" != mcr.microsoft.com/playwright:* ]]; do
          case "$1" in
            -e) shift; export "$1" ;;
            *:/probe:ro) probe="${1%:/probe:ro}" ;;
            *:/out|*:/out:rw) out="${1%:/out*}" ;;
          esac
          shift
        done
        shift  # image
        [[ "$#" == 3 && "$1" == sh && "$2" == -ec && "$OUT_DIR" == /out ]]
        export OUT_DIR="${out:?missing browser output mount}"
        mkdir "$STATE/playwright"
        cd "$STATE/playwright"
        # Map the read-only mount into this process and run the driver's shell body.
        exec "$1" "$2" "${3//\/probe\//"$probe/"}" ;;
      *curl*) exec curl "$@" ;;
      *)
        name=fake-listener
        publish=
        while (( $# )); do
          case "$1" in
            -p) shift; publish="$1" ;;
            --name) shift; name="$1" ;;
            --name=*) name="${1#*=}" ;;
          esac
          shift
        done
        echo "occupy $publish" >> "$CALLS"
        [[ "$publish" == "127.0.0.1:$EXPECTED_PORT:$EXPECTED_PORT" && "$CASE" != busy-* ]]
        echo "$name" > "$STATE/busy"
        echo fake-listener ;;
    esac ;;
esac
"""


# The driver checks the PID of script(1), which exits after the foreground just
# command dies. Wait for both events before returning control to the driver.
_RECORD_TERMINAL = r"""
echo "$$" > "$STATE/terminal"
exec "$REAL_SCRIPT" "$@"
"""

_END_SESSION = r"""
kill "$(cat "$STATE/session")"
terminal=$(cat "$STATE/terminal")
while kill -0 "$terminal" 2>/dev/null; do sleep 0.01; done
"""


@pytest.fixture
def run_acceptance(tmp_path):
    root = tmp_path / "checkout"
    ci = root / "script/ci"
    shutil.copytree(_SCRIPT.parent, ci)
    shutil.copy(_ROOT / "script/host_yaml.sh", root / "script")
    shutil.copy(_ROOT / "README.md", root)
    version = root / ".base/dist/script/base/just-version.sh"
    version.parent.mkdir(parents=True)
    version.write_text("#!/bin/sh\necho 1.0.0\n")
    version.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # Simulate availability without binding the runner's real port.
    (bin_dir / "sitecustomize.py").write_text("""
import errno
import os
import socket
from pathlib import Path
from unittest.mock import MagicMock

def bind(address):
    assert address == ("0.0.0.0", int(os.environ["EXPECTED_PORT"]))
    case = os.environ["CASE"]
    launched = (Path(os.environ["STATE"]) / "session").exists()
    if case.startswith("busy-at-start") or (case == "busy-after-probe" and launched):
        raise OSError(errno.EADDRINUSE, "Address already in use")

socket.socket = MagicMock()
socket.socket.return_value.__enter__.return_value.bind.side_effect = bind
""")
    for name, body in (("just", _JUST), ("docker", _DOCKER), ("curl", _CURL),
                       ("npm", "exit 0"), ("node", _NODE), ("script", _RECORD_TERMINAL),
                       ("end-session", _END_SESSION)):
        path = bin_dir / name
        path.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
        path.chmod(0o755)
    calls = tmp_path / "calls"
    calls.touch()

    def run(case, serve_port=None):
        assert (ci / _SCRIPT.name).is_file(), "missing stream README acceptance driver"
        if serve_port is not None:
            host_yaml = root / "config/host.yaml"
            host_yaml.parent.mkdir(exist_ok=True)
            host_yaml.write_text(f"livestream:\n  ports:\n    serve: {serve_port}\n")
        result = subprocess.run(
            ["bash", str(ci / _SCRIPT.name)], cwd=root, timeout=20,
            env=dict(PATH=f"{bin_dir}:{os.environ['PATH']}", HOME=str(tmp_path),
                     GITHUB_WORKSPACE=str(root), GITHUB_RUN_ID="428", GITHUB_RUN_ATTEMPT="3",
                     CALLS=str(calls), STATE=str(tmp_path), CASE=case, PYTHONPATH=str(bin_dir),
                     REAL_SCRIPT=shutil.which("script"),
                     EXPECTED_PORT=str(5173 if serve_port is None else serve_port),
                     DOCKER_HOST="unix:///nonexistent-stream-readme-test.sock"),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        return result, calls.read_text().splitlines(), root

    return run


@pytest.mark.parametrize("serve_port", [None, 43795], ids=["default", "configured"])
@pytest.mark.parametrize("case", ["good", "busy-at-start", "busy-after-probe"])
def test_readme_sessions_open_the_advertised_urls_and_stop_the_reapable_project(
    run_acceptance, jobs, case, serve_port
):
    result, calls, root = run_acceptance(case, serve_port)
    assert result.returncode == 0, result.stdout
    configured_port = 5173 if serve_port is None else serve_port
    first_port = configured_port if case == "good" else 49122
    listener = f"occupy 127.0.0.1:{configured_port}:{configured_port}"
    if case != "good":
        assert not any(call.startswith("occupy ") for call in calls)
        assert not any(call.startswith("docker rm ") for call in calls)
    notice = f"port {configured_port} busy on host; normal launch expected to fall back"
    assert result.stdout.splitlines().count(notice) == (case != "good")
    setup, apply, build, launch = _readme_commands()
    project = "isaac-streamreadme-428-3"
    first = (root / "evidence/830/normal.log").read_text().split("Viewer: ")[1].split()[0]
    assert first.endswith(f":{first_port}"), first
    second = "http://192.0.2.18:49123"
    stop = "just docker stop"
    expected = [
        setup, "just docker setup set --local deploy.gpu_mode force", apply, build,
        launch, f"launch {project}", f"http 200 {first}",
        f"browser 0 {first}", stop,
        *([listener] if case == "good" else []),
        launch, f"launch {project}", f"http 200 {second}",
        *(["docker rm -f fake-listener"] if case == "good" else []),
        stop, f"docker ps -aq --filter label=com.docker.compose.project={project}",
    ]
    pos = 0
    for event in expected:
        assert event in calls[pos:], (event, calls)
        pos = calls.index(event, pos) + 1
    assert calls.count(launch) == 2
    evidence = root / "evidence/830"
    assert f"Viewer: {first}" in (evidence / "normal.log").read_text()
    assert (evidence / "normal-http.log").read_text().strip() == f"HTTP 200 {first}"
    assert (evidence / "fallback-http.log").read_text().strip() == f"HTTP 200 {second}"
    expected_yaml = "absent" if serve_port is None else "present"
    resolved = "unset" if serve_port is None else str(serve_port)
    assert (evidence / "serve-port.log").read_text().strip() == (
        f"serve_port={configured_port} host_yaml={expected_yaml} host_yaml_serve={resolved}"
    )
    for launch_name in ("normal", "fallback"):
        assert "stub viewer-ctr logs" in (
            evidence / f"{launch_name}-container-viewer-ctr.log"
        ).read_text()
    frames = [p for p in root.rglob("video_frame.png") if p.read_bytes() == b"captured-video\n"]
    assert any("evidence" in p.relative_to(root).parts for p in frames), frames
    upload_paths = jobs[_JOB]["with"]["artifact-path"].splitlines()
    uploaded = [path for pattern in upload_paths for path in root.glob(pattern.strip())]
    assert any(path == frame or path in frame.parents for frame in frames for path in uploaded), (
        frames, upload_paths
    )


def test_playwright_runs_the_mounted_probe(run_acceptance):
    result, calls, _ = run_acceptance("good")
    assert result.returncode == 0, result.stdout
    assert calls.count("node probe.mjs exit 0") == 1


def test_probe_container_failure_fails_acceptance(run_acceptance):
    result, calls, _ = run_acceptance("probe-error")
    assert result.returncode != 0, result.stdout
    assert "node probe.mjs exit 37" in calls


@pytest.mark.parametrize("case", ["session-dies-after-http", "session-dies-before-stop"])
def test_acceptance_rejects_a_dead_session(run_acceptance, case):
    result, calls, _ = run_acceptance(case)
    assert "HTTP 200 http://192.0.2.17:5173" in result.stdout
    if case == "session-dies-after-http":
        assert "start playwright" not in calls, calls
    else:
        assert "node probe.mjs exit 0" in calls, calls
    assert result.returncode != 0, result.stdout
    # The EXIT trap still stops the project. stop_session must not reach its stop.
    assert calls[-1] == "just docker stop", calls
    assert "just docker stop" not in calls[:-1], calls


@pytest.mark.parametrize("case,event", [
    ("stale-port", "advertised 5173"),
    ("black-frame", "browser 0 http://192.0.2.17:5173"),
    ("leftover", "remaining project container"),
    ("ps-failed", "project inspection failed"),
])
def test_acceptance_fails_on_a_broken_session(run_acceptance, case, event):
    result, calls, _ = run_acceptance(case)
    if case == "stale-port":
        calls = calls[calls.index("occupy 127.0.0.1:5173:5173") + 1:]
    assert event in calls, calls
    assert result.returncode != 0, result.stdout


def test_busy_host_rejects_5173_on_the_fallback_launch(run_acceptance):
    result, calls, _ = run_acceptance("busy-at-start-stale-port")
    assert not any(call.startswith("occupy ") for call in calls)
    assert "advertised 5173" in calls
    assert "Unexpected viewer port for fallback launch" in result.stdout
    assert result.returncode != 0


def test_viewer_ignoring_a_free_configured_port_fails_acceptance(run_acceptance):
    # The configured port 43795 is free but the viewer advertises another one.
    result, calls, _ = run_acceptance("ignored-config", 43795)
    assert "advertised 49122" in calls
    assert "Unexpected viewer port for normal launch" in result.stdout
    assert result.returncode != 0
    assert not any(call.startswith(("http ", "browser ")) for call in calls), calls


def test_unrelated_log_url_cannot_replace_a_missing_viewer_url(run_acceptance):
    result, calls, _ = run_acceptance("missing-url")
    assert "just run stream" in calls
    assert not any(call.startswith(("http ", "browser ")) for call in calls), calls
    assert result.returncode != 0, result.stdout


@pytest.mark.parametrize(("host", "port"), [("192.0.2.17", 5173), ("192.0.2.18", 49123)],
                         ids=["normal", "fallback"])
def test_http_201_cannot_count_as_a_successful_open(run_acceptance, host, port):
    result, calls, _ = run_acceptance(f"http-201-{port}")
    url = f"http://{host}:{port}"
    rejected = calls.index(f"http 201 {url}")
    if result.returncode == 0:
        assert f"http 200 {url}" in calls[rejected + 1:], calls
