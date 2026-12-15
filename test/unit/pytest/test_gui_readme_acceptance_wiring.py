import json
import os
from pathlib import Path
import re
import runpy
import shutil
import signal
import subprocess

import pytest
import yaml
from gpu_pin import GPU_REUSABLE

pytestmark = pytest.mark.gui

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = Path("script/ci/gui_readme_acceptance.sh")
JOB = "gui-readme-acceptance"
PROJECT = "isaac-gui-readme-829-2"


def runner_path():
    path = ROOT / SCRIPT
    assert path.is_file(), f"Missing {SCRIPT}"
    return path


def script_commands():
    return "\n".join(
        line for line in runner_path().read_text().splitlines() if not line.lstrip().startswith("#")
    )


@pytest.fixture(scope="module")
def jobs():
    return yaml.safe_load((ROOT / ".github/workflows/main.yaml").read_text())["jobs"]


def desktop_commands():
    readme = (ROOT / "README.md").read_text()
    section = readme.split("\n## Desktop GUI\n", 1)[1].split("\n## ", 1)[0]
    block = re.search(r"^```bash\n(.*?)^```$", section, re.MULTILINE | re.DOTALL)
    assert block, "Desktop GUI needs a shell example"
    commands = block[1].splitlines()
    assert commands == [
        "just docker build -t gui",
        "just docker run -t gui -d",
        "just docker exec -t gui /isaac-sim/isaac-sim.sh",
    ]
    return commands


def test_acceptance_script_is_executable_bash():
    runner = runner_path()
    assert os.access(runner, os.X_OK)
    subprocess.run(["bash", "-n", runner], check=True)


def test_acceptance_uses_the_release_checkout_and_pinned_just():
    code = script_commands()
    for required in (
        "release_archive_tree.sh", "just-version.sh", "just.systems/install.sh", "--tag",
        "just setup slug", "just docker setup apply", "just docker stop",
    ):
        assert required in code


def test_desktop_example_uses_readme_extraction_and_the_gui_probe():
    desktop_commands()
    code = script_commands()
    assert re.search(r"\bsed\b", code) and "README.md" in code
    assert "test/gui/gui_probe.py" in code
    assert not re.search(r"\bdocker\s+build\b[^\n]*--target\b", code.replace("\\\n", " "))
    assert "xvfb-run" not in code


def test_job_runs_on_the_scoped_gpu_runner_and_uploads_logs(jobs):
    assert JOB in jobs
    job = jobs[JOB]
    runtime = jobs["gui-runtime"]
    assert job["uses"] == GPU_REUSABLE
    assert set(job["needs"]) == set(runtime["needs"])
    assert " ".join(job["if"].split()) == " ".join(runtime["if"].split())
    inputs = job["with"]
    assert inputs["run-script"] == f"bash {SCRIPT}"
    labels = set(json.loads(inputs["runner-labels"]))
    runtime_labels = set(json.loads(runtime["with"]["runner-labels"]))
    assert {label for label in labels if not label.startswith("vram-gb-")} == {
        label for label in runtime_labels if not label.startswith("vram-gb-")
    }
    assert "vram-gb-8" in labels
    assert inputs["reap-container-filter"] == (
        "label=com.docker.compose.project=isaac-gui-readme-${{ github.run_id }}-${{ github.run_attempt }}"
    )
    assert inputs["artifact-name"] == JOB
    assert inputs["artifact-path"] == f"artifacts/{JOB}"
    assert inputs["artifact-when"] == "always"


def test_gate_waits_for_gui_readme_acceptance(jobs):
    assert JOB in jobs["gate"]["needs"]


def test_full_release_gate_requires_gui_readme_acceptance(jobs):
    needs = {name: {"result": "success"} for name in jobs["gate"]["needs"] if name != JOB}
    needs["changes"]["outputs"] = {"release_lane": "full"}
    evaluate = runpy.run_path(str(ROOT / "script/ci/gate_result.py"))["evaluate"]
    ok, messages = evaluate(needs)
    assert not ok
    assert f"FAIL {JOB}: missing" in messages
    needs[JOB] = {"result": "success"}
    assert evaluate(needs)[0]


def test_acceptance_script_changes_select_gui():
    classify = runpy.run_path(str(ROOT / "script/ci/changed_groups.py"))["classify"]
    assert classify(str(runner_path().relative_to(ROOT))) == {"gui"}


def executable(path, body):
    path.write_text("#!/usr/bin/env bash\nset -eu\n" + body)
    path.chmod(0o755)


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    repo = tmp_path / "checkout"
    ci = repo / "script/ci"
    shutil.copytree(ROOT / "script/ci", ci, symlinks=True)
    shutil.copy2(ROOT / "README.md", repo)
    executable(ci / "release_archive_tree.sh", '''
destination=$1
[[ $destination == /* ]] || destination=$PWD/$destination
(cd "$SOURCE" && bash script/ci/release_archive_tree.sh "$destination")
if [[ -f "$STATE/archive-readme" ]]; then cp "$STATE/archive-readme" "$1/README.md"; fi
touch "$1/.acceptance-test-bundle"
''')
    tools = tmp_path / "bin"
    tools.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("STATE", str(tmp_path))
    monkeypatch.setenv("SOURCE", str(ROOT))
    monkeypatch.setenv("GITHUB_RUN_ID", "829")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    monkeypatch.delenv("DISPLAY", raising=False)
    executable(tools / "curl", '''cat <<'INSTALL'
set -eu
[[ " $* " == *" --tag $("$SOURCE/.base/dist/script/base/just-version.sh") "* ]]
while [[ "$1" != --to ]]; do shift; done
mkdir -p "$2"
cp "$STATE/bin/just" "$2/just"
INSTALL
''')
    (tools / "wget").symlink_to(tools / "curl")
    executable(tools / "just", r'''
printf '%s\t%s\t%s\n' "$PWD" "${DISPLAY:-}" "just $*" >> "$STATE/just.log"
case "$*" in
  --version)
    echo "just $("$SOURCE/.base/dist/script/base/just-version.sh")"
    ;;
  'docker setup set --local project.name '*)
    echo "${!#}" > .test-project
    ;;
  'docker setup apply')
    [[ -f .acceptance-test-bundle ]]
    gui=false
    if [[ -n "${DISPLAY:-}" ]]; then
      [[ -f "$STATE/sidecar" ]]
      gui=true
    fi
    if [[ -z "${DISPLAY:-}" && $OUTCOME == wrong-detection ]]; then
      echo wrong-detection >> "$STATE/checkpoints"
      gui=true
    fi
    echo "SETUP_GUI_DETECTED=$gui" > .env.generated
    echo "[setup] GUI=$gui/auto"
    ;;
  'docker run -t gui -d')
    project=${COMPOSE_PROJECT_NAME:-}
    if [[ -f .test-project ]]; then project=$(cat .test-project); fi
    echo "$project" >> "$STATE/projects"
    echo "$PWD" > "$STATE/service"
    case "$OUTCOME" in
      INT|TERM) kill -s "$OUTCOME" 0 ;;
      failure) exit 42 ;;
    esac
    ;;
  'docker exec -t gui /isaac-sim/isaac-sim.sh')
    [[ $(cat "$STATE/service") == "$PWD" ]]
    if [[ -z "${DISPLAY:-}" ]]; then
      echo negative-launch >> "$STATE/checkpoints"
      case "$OUTCOME" in
        wrong-error) echo 'unrelated error' >&2; exit 1 ;;
        zero-exit) echo 'GLFW initialization failed' >&2; exit 0 ;;
        *) echo 'GLFW initialization failed' >&2; exit 1 ;;
      esac
    fi
    echo 'GUI ready in 1.0s; triggering Create/Shape/Cube'
    ;;
  'docker stop')
    touch "$STATE/stopped"
    if [[ -f "$STATE/service" && $(cat "$STATE/service") == "$PWD" ]]; then rm "$STATE/service"; fi
    ;;
esac
''')
    executable(tools / "docker", r'''
printf '%s\n' "$*" >> "$STATE/docker.log"
[[ $1 != container ]] || shift
case "$1" in
  run)
    name=sidecar-id
    for ((i=2; i <= $#; i++)); do
      case "${!i}" in
        --name) i=$((i+1)); name=${!i} ;;
        --name=*) name=${!i#--name=} ;;
      esac
    done
    echo "$name" > "$STATE/sidecar"
    if [[ " $* " == *" --rm "* ]]; then touch "$STATE/auto-remove"; fi
    echo sidecar-id
    ;;
  rm|stop|kill)
    for arg in "$@"; do
      if [[ -f "$STATE/sidecar" && ( $arg == sidecar-id || $arg == "$(cat "$STATE/sidecar")" ) ]]; then
        if [[ $1 == rm || -f "$STATE/auto-remove" ]]; then rm "$STATE/sidecar"; fi
      fi
    done
    ;;
  exec)
    if [[ " $* " == *" convert "* ]]; then
      cat > /dev/null
      case "$OUTCOME" in
        black-window) dark='\x00\x00\x00\xff'; light=$dark ;;
        uniform-gray) dark='\x20\x20\x20\xff'; light=$dark ;;
        *) dark='\x04\x04\x04\xff'; light='\x2b\x2b\x2b\xff' ;;
      esac
      for ((i=0; i<140; i++)); do printf '%b' "$dark" "$dark" "$dark" "$light" "$light"; done
    fi
    ;;
  ps|ls)
    if [[ -f "$STATE/service" ]]; then echo gui-id; fi
    if [[ -f "$STATE/sidecar" && "$*" != *com.docker.compose.service=* ]]; then echo sidecar-id; fi
    if [[ $OUTCOME == leaked-container && -f "$STATE/stopped" &&
          " $* " == *"label=com.docker.compose.project=isaac-gui-readme-829-2"* ]]; then
      for arg in "$@"; do
        if [[ $arg == --all || $arg =~ ^-[^-]*a ]]; then
          echo leaked-container >> "$STATE/checkpoints"
          echo stopped-gui-id
          break
        fi
      done
    fi
    ;;
esac
''')
    return repo


def run_acceptance(checkout):
    assert (checkout / SCRIPT).is_file(), f"Missing {SCRIPT}"
    with subprocess.Popen(
        [checkout / SCRIPT], cwd=checkout, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, start_new_session=True,
    ) as process:
        try:
            output, _ = process.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            output, _ = process.communicate()
            pytest.fail(f"Acceptance script timed out:\n{output}")
    return process.returncode, output


@pytest.mark.parametrize(("outcome", "status"), [("success", 0), ("failure", 42), ("INT", 130), ("TERM", 143)])
def test_stops_checkout_and_removes_xvfb_on_every_exit(checkout, tmp_path, monkeypatch, outcome, status):
    monkeypatch.setenv("OUTCOME", outcome)
    returncode, output = run_acceptance(checkout)
    assert returncode == status, output
    docker = (tmp_path / "docker.log").read_text().splitlines()
    sidecar = next(line for line in docker if re.search(r"\brun\b", line) and "Xvfb" in line)
    assert (
        "/tmp/.X11-unix:/tmp/.X11-unix" in sidecar
        or re.search(r"(?:source|src)=/tmp/\.X11-unix\b", sidecar)
        and re.search(r"(?:target|dst|destination)=/tmp/\.X11-unix\b", sidecar)
    )
    assert f"com.docker.compose.project={PROJECT}" in sidecar
    assert not (tmp_path / "sidecar").exists(), "Xvfb container leaked"
    assert not (tmp_path / "service").exists(), "GUI service leaked"
    assert set((tmp_path / "projects").read_text().splitlines()) == {PROJECT}

    calls = [line.split("\t") for line in (tmp_path / "just.log").read_text().splitlines()]
    commands = [command for _, _, command in calls]
    assert commands[-1] == "just docker stop"
    build, run, launch = desktop_commands()
    positive = [command for cwd, display, command in calls if display and Path(cwd) != checkout]
    assert commands.index("just setup slug") < commands.index("just docker setup apply")
    assert positive.index("just docker setup apply") < positive.index(build)
    assert positive.index(build) < positive.index(run)
    if outcome == "success":
        assert positive.index(run) < positive.index(launch)
        negative = [command for _, display, command in calls if not display]
        assert negative.index("just docker setup apply") < negative.index(run) < negative.index(launch)


@pytest.mark.parametrize("index", [0, 1, 2], ids=["build", "run", "exec"])
def test_missing_archived_readme_command_fails_acceptance(checkout, tmp_path, monkeypatch, index):
    missing = desktop_commands()[index]
    readme = (ROOT / "README.md").read_text()
    (tmp_path / "archive-readme").write_text(readme.replace(f"\n{missing}\n", "\n", 1))
    monkeypatch.setenv("OUTCOME", "success")
    returncode, output = run_acceptance(checkout)
    assert returncode != 0, output
    log = tmp_path / "just.log"
    if log.exists():
        assert missing not in [line.split("\t")[-1] for line in log.read_text().splitlines()]


@pytest.mark.parametrize(("outcome", "checkpoint"), [
    ("wrong-detection", "wrong-detection"),
    ("wrong-error", "negative-launch"),
    ("zero-exit", "negative-launch"),
    ("leaked-container", "leaked-container"),
])
def test_acceptance_rejects_invalid_controls_and_leftover_containers(
    checkout, tmp_path, monkeypatch, outcome, checkpoint,
):
    monkeypatch.setenv("OUTCOME", outcome)
    returncode, output = run_acceptance(checkout)
    assert checkpoint in (tmp_path / "checkpoints").read_text().splitlines(), output
    assert returncode != 0, output


def test_black_window_screenshot_fails_acceptance(checkout, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTCOME", "black-window")
    returncode, output = run_acceptance(checkout)
    assert returncode != 0, output
    assert "GUI window is black or too dim" in output
    assert not (tmp_path / "checkpoints").exists()


def test_uniform_gray_screenshot_fails_acceptance(checkout, tmp_path, monkeypatch):
    monkeypatch.setenv("OUTCOME", "uniform-gray")
    returncode, output = run_acceptance(checkout)
    assert returncode != 0, output
    assert "luminance spread" in output
    assert not (tmp_path / "checkpoints").exists()
