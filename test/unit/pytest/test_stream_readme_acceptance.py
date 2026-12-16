import os
import re
import runpy
import shutil
import subprocess
from pathlib import Path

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


_JUST = r"""
echo "just $*" >> "$CALLS"
case "$*" in
  "setup slug") echo checkout-slug > "$STATE/project" ;;
  "docker setup set --local project.name "*) echo "${!#}" > "$STATE/project" ;;
  "docker setup apply") echo "PROJECT_NAME=$(cat "$STATE/project")" > .env.generated ;;
  "run stream --config "*)
    source .env.generated
    echo "launch $PROJECT_NAME" >> "$CALLS"
    [[ -f "$4" ]]
    port=$(sed -n 's/^serve_port *= *//p' "$4")
    grep -q '^signal_port *=' "$4"
    grep -q '^media_port *=' "$4"
    grep -qF -- '--/exts/omni.services.transport.server.http/port=21004' "$4"
    host=localhost
    if [[ "$CASE" == stale-port ]]; then port=5173; fi
    echo "$$" > "$STATE/session"
    echo "advertised $port" >> "$CALLS"
    echo "Accepting connections at http://localhost:5173"
    if [[ "$CASE" == missing-url ]]; then
      echo "Viewer: unavailable"
      exit 0
    fi
    echo "Viewer: http://$host:$port"
    signal_port=$(sed -n 's/^signal_port *= *//p' "$4")
    media_port=$(sed -n 's/^media_port *= *//p' "$4")
    if [[ "$CASE" == foreign-kit ]]; then signal_port=1; media_port=2; fi
    if [[ "$CASE" != missing-url ]]; then
      echo "[Info] [omni.kit.livestream.app.plugin] Started primary stream server on signal port $signal_port and stream port $media_port"
    fi
    if [[ "$CASE" == kit-aborted ]]; then
      echo "[Error] [omni.services.transport.server.http] address already in use"
      echo "terminate called after throwing an instance of std::runtime_error"
      echo "KIT-LOG-LAST-LINE"
      exit 134
    fi
    if [[ "$CASE" == port-conflict-live ]]; then
      echo "[Error] [omni.services.transport.server.http] address already in use"
    fi
    echo "Kit listening at http://localhost:8000"
    for ((i=0; i<200; i++)); do
      [[ "$(cat "$STATE/session")" == "$$" ]] || exit 0
      sleep 0.05
    done
    exit 1 ;;
  "docker stop")
    echo stopped > "$STATE/session"
    touch "$STATE/final-stop" ;;
esac
"""

_CURL = r"""
case "$*" in
  *just.systems/install.sh*) exit 0 ;;
esac
url=
for arg do
  case "$arg" in http://*) url="$arg" ;; esac
done
test -n "$url"
status=200
if [[ "$CASE" == http-201 && ! -e "$STATE/replied-201" ]]; then
  touch "$STATE/replied-201"
  status=201
fi
echo "http $status $url" >> "$CALLS"
kill -0 "$(cat "$STATE/session")"
if [[ "$CASE" == session-dies-after-http && ! -e "$STATE/second" ]]; then
  end-session
fi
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
  ps)
    echo "docker $*" >> "$CALLS"
    if [[ "$CASE" == ps-failed && -e "$STATE/final-stop" ]]; then
      echo "project inspection failed" >> "$CALLS"
      exit 1
    fi
    if [[ "$CASE" == leftover && -e "$STATE/final-stop" ]]; then
      echo "remaining project container" >> "$CALLS"
      echo deadbeef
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
        shift
        [[ "$#" == 3 && "$1" == sh && "$2" == -ec && "$OUT_DIR" == /out ]]
        export OUT_DIR="${out:?missing browser output mount}"
        mkdir "$STATE/playwright"
        cd "$STATE/playwright"
        exec "$1" "$2" "${3//\/probe\//"$probe/"}" ;;
      *curl*) exec curl "$@" ;;
      *ports.py*) echo '21001 21002 21003 21004' ;;
    esac ;;
esac
"""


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
    shutil.copy(_ROOT / "script/owv_image.sh", ci.parent)
    shutil.copy(_ROOT / "README.md", root)
    version = root / ".base/dist/script/base/just-version.sh"
    version.parent.mkdir(parents=True)
    version.write_text("#!/bin/sh\necho 1.0.0\n")
    version.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("just", _JUST), ("docker", _DOCKER), ("curl", _CURL),
                       ("npm", "exit 0"), ("node", _NODE), ("script", _RECORD_TERMINAL),
                       ("end-session", _END_SESSION)):
        path = bin_dir / name
        path.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
        path.chmod(0o755)
    calls = tmp_path / "calls"
    calls.touch()

    def run(case):
        assert (ci / _SCRIPT.name).is_file(), "missing stream README acceptance driver"
        result = subprocess.run(
            ["bash", str(ci / _SCRIPT.name)], cwd=root, timeout=20,
            env=dict(PATH=f"{bin_dir}:{os.environ['PATH']}", HOME=str(tmp_path),
                     GITHUB_WORKSPACE=str(root), GITHUB_RUN_ID="428", GITHUB_RUN_ATTEMPT="3",
                     CALLS=str(calls), STATE=str(tmp_path), CASE=case, PYTHONPATH=str(bin_dir),
                     REAL_SCRIPT=shutil.which("script"),
                     DOCKER_HOST="unix:///nonexistent-stream-readme-test.sock"),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        return result, calls.read_text().splitlines(), root

    return run


def test_readme_session_opens_configured_url_and_stops_the_reapable_project(run_acceptance, jobs):
    result, calls, root = run_acceptance("good")
    assert result.returncode == 0, result.stdout
    setup, apply, build, launch = _readme_commands()
    project = "isaac-streamreadme-428-3"
    url = "http://localhost:21003"
    command, = [call for call in calls if call.startswith(launch + " --config ")]
    expected = [setup, "just docker setup set --local deploy.gpu_mode force", apply, build,
                command, f"launch {project}", f"http 200 {url}", f"browser 0 {url}",
                "just docker stop", f"docker ps -aq --filter label=com.docker.compose.project={project}"]
    assert [calls.index(event) for event in expected] == sorted(calls.index(event) for event in expected)
    evidence = root / "evidence/830"
    assert f"Viewer: {url}" in (evidence / "normal.log").read_text()
    assert (evidence / "normal-http.log").read_text().strip() == f"HTTP 200 {url}"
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
    assert "Kit log tail" in result.stdout
    assert "Started primary stream server" in result.stdout
    assert "node probe.mjs exit 37" in calls


@pytest.mark.parametrize("case", ["session-dies-after-http", "session-dies-before-stop"])
def test_acceptance_rejects_a_dead_session(run_acceptance, case):
    result, calls, _ = run_acceptance(case)
    assert "HTTP 200 http://localhost:21003" in result.stdout
    if case == "session-dies-after-http":
        assert "start playwright" not in calls, calls
    else:
        assert "node probe.mjs exit 0" in calls, calls
    assert result.returncode != 0, result.stdout
    assert calls[-1] == "just docker stop", calls
    assert "just docker stop" not in calls[:-1], calls


@pytest.mark.parametrize("case,event", [
    ("stale-port", "advertised 5173"),
    ("black-frame", "browser 0 http://localhost:21003"),
    ("leftover", "remaining project container"),
    ("ps-failed", "project inspection failed"),
])
def test_acceptance_fails_on_a_broken_session(run_acceptance, case, event):
    result, calls, _ = run_acceptance(case)
    assert event in calls, calls
    assert result.returncode != 0, result.stdout


def test_unrelated_log_url_cannot_replace_a_missing_viewer_url(run_acceptance):
    result, calls, _ = run_acceptance("missing-url")
    assert any(call.startswith("just run stream --config ") for call in calls)
    assert not any(call.startswith(("http ", "browser ")) for call in calls), calls
    assert result.returncode != 0, result.stdout


def test_http_201_cannot_count_as_a_successful_open(run_acceptance):
    result, calls, _ = run_acceptance("http-201")
    assert "http 201 http://localhost:21003" in calls
    assert result.returncode != 0


@pytest.mark.parametrize("case", ["kit-aborted", "port-conflict-live"])
def test_kit_failure_fails_before_the_probe_with_its_cause(run_acceptance, case):
    result, calls, _ = run_acceptance(case)
    assert result.returncode != 0, result.stdout
    assert "start playwright" not in calls, calls
    assert "address already in use" in result.stdout
    assert "No such process" not in result.stdout
    if case == "kit-aborted":
        assert "exit code 134" in result.stdout
        assert "KIT-LOG-LAST-LINE" in result.stdout


def test_session_ending_after_the_probe_reports_its_exit_code(run_acceptance):
    result, calls, _ = run_acceptance("session-dies-before-stop")
    assert result.returncode != 0, result.stdout
    assert "node probe.mjs exit 0" in calls
    assert "Kit session exited" in result.stdout
    assert "No such process" not in result.stdout


def test_kit_listening_on_other_ports_cannot_pass_the_probe(run_acceptance):
    result, calls, _ = run_acceptance("foreign-kit")
    assert "node probe.mjs exit 0" in calls
    assert result.returncode != 0, result.stdout
    assert "Started primary stream server on signal port 21001 and stream port 21002" in result.stdout
