# Not covered in hosted pytest:
# - "just run scene --help" passes --help as the USD argument to the scene
#   launcher inside a running headless container. The missing-USD error is local.
# - Fresh-checkout build setup provisions its config tools with Docker. The
#   daemon-free preview uses an already configured checkout. Resolving the real
#   Compose services and building their Dockerfile stages belongs to the CI matrix.
# - Hook tests observe Isaac's identity guard, cache directories and viewer
#   lifecycle. Base owns module contents and hook dispatch.

import fnmatch
import json
import re
import shlex
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.core
ROOT = Path(__file__).resolve().parents[3]
STAGES = ("devel", "test", "headless", "gui", "stream")
WORKFLOW = Path(".github/workflows/ci-just-build-stages.yaml")


def just(cwd, *args):
    return subprocess.run(
        ["just", *args], cwd=cwd, capture_output=True, text=True, timeout=30,
    )


def checked_compose_previews(checkout, stdout):
    env = (checkout / ".env.generated").read_text()
    [project] = re.findall(r"^PROJECT_NAME=(.+)$", env, re.MULTILINE)
    previews = [shlex.split(line) for line in stdout.splitlines()
                if line.startswith("[dry-run] docker compose ")]
    assert previews, stdout
    for cmd in previews:
        pairs = list(zip(cmd, cmd[1:]))
        assert ("-p", project) in pairs, cmd
        assert ("-f", str(checkout / "compose.yaml")) in pairs, cmd
    return previews


def listed_recipes(cwd):
    result = just(cwd, "--list", "--list-submodules")
    assert result.returncode == 0, result.stderr
    entries = {}
    for line in result.stdout.splitlines():
        entry = line.partition("#")[0].rstrip()
        if re.match(r"^    \S", entry):
            group = entry.split()[0].removesuffix(":")
            entries[group] = set()
        elif entry.startswith("        "):
            entries[group].add(entry.split()[0])
    return entries


def test_isaac_recipe_inventory():
    assert listed_recipes(ROOT) == {
        "default": set(),
        "base": {"completions", "default", "help", "init", "update", "upgrade"},
        "docker": {"build", "default", "exec", "help", "prune", "run", "setup", "setup-tui",
                   "start", "stop"},
        "template": {"default", "help", "new"},
        "run": {"scene", "stream"},
        "setup": {"slug"},
        "test": {"hosted", "coverage-badge"},
    }


@pytest.mark.parametrize(("args", "status", "diagnostic"), [
    (("run", "stream", "--help"), 1, "justfile does not contain recipe `--help`"),
    (("setup", "slug", "--help"), 1, "justfile does not contain recipe `--help`"),
    (("test", "hosted", "--help"), 1, "justfile does not contain recipe `--help`"),
    (("test", "coverage-badge", "--help"), 2, "--coverage-badge needs a release version"),
    (("test", "coverage-badge"), 1, "recipe `coverage-badge` got 0 positional arguments but takes 1"),
    (("run", "scene"), 1, "recipe `scene` got 0 positional arguments but takes at least 1"),
], ids=["stream-help", "slug-help", "hosted-help", "badge-help", "missing-version", "missing-usd"])
def test_recipe_argument_errors(args, status, diagnostic):
    result = just(ROOT, *args)
    assert result.returncode == status, result.stderr
    assert diagnostic in result.stderr


@pytest.mark.parametrize("stage", STAGES)
def test_build_preview_selects_stage(configured_checkout, stage):
    result = just(configured_checkout, "docker", "build", "-t", stage, "--dry-run")
    assert result.returncode == 0, result.stderr
    previews = checked_compose_previews(configured_checkout, result.stdout)
    builds = [cmd for cmd in previews if "build" in cmd]
    assert [cmd[-1] for cmd in builds] == [stage], result.stdout


@pytest.mark.parametrize("verb", ["build", "run", "stop"])
def test_pre_hook_refuses_shared_identity(configured_checkout, docker_calls, verb):
    result = just(configured_checkout, "docker", verb)
    assert result.returncode == 3, result.stderr
    assert f"refusing to {verb}: this checkout uses the shared" in result.stderr
    assert "just setup slug" in result.stderr


def test_stream_hooks_start_and_remove_checkout_viewer(configured_checkout, docker_calls):
    root = configured_checkout
    viewer = "cc-isaac-owv-demo"
    (root / ".env.generated").write_text(
        f"USER_NAME=cc\nIMAGE_NAME=isaac\nPROJECT_NAME=local-isaac-demo\nWS_PATH={root}\n"
    )
    (root / "config").mkdir()
    (root / "config/host.yaml").write_text("livestream:\n  ports:\n    serve: 5123\n")
    result = just(root, "docker", "run", "-t", "stream", "-d")
    assert result.returncode == 0, result.stderr
    assert (root / "isaac-sim/kit/cache").is_dir()
    calls = [json.loads(line) for line in docker_calls.read_text().splitlines()]
    [launch] = [args for args in calls if args[0] == "run" and "VIEWER_UI_MODE=stream-only" in args]
    assert launch[launch.index("--name") + 1] == viewer
    assert "SERVE_PORT=5123" in launch

    docker_calls.write_text("")
    result = just(root, "docker", "stop")
    assert result.returncode == 0, result.stderr
    assert ["rm", "-f", viewer] in [json.loads(line) for line in docker_calls.read_text().splitlines()]


def stage_workflow():
    path = ROOT / WORKFLOW
    assert path.is_file(), f"Missing hosted stage-build workflow: {WORKFLOW}"
    return yaml.safe_load(path.read_text())


@pytest.mark.parametrize(("job_name", "stages", "command"), [
    ("core-just-build", STAGES, 'just docker build -t "$STAGE"'),
    ("core-just-build-no-cache", ("devel",), 'just docker build -t "$STAGE" --no-cache'),
], ids=["stage-builds", "no-cache"])
def test_hosted_stage_matrix_builds_with_readme_just(job_name, stages, command):
    workflow = stage_workflow()
    job = workflow["jobs"][job_name]
    assert sorted(job["strategy"]["matrix"]["stage"]) == sorted(stages)
    assert job["runs-on"].startswith("ubuntu-")
    assert not job.get("continue-on-error")

    steps = job["steps"]
    assert any(re.fullmatch(r"actions/checkout@(?:v\d+(?:\.\d+)*|[0-9a-f]{40})", step.get("uses", ""))
               for step in steps)
    installers = {
        line for line in (ROOT / "README.md").read_text().splitlines()
        if line.startswith(("curl ", "wget ")) and "just.systems/install.sh" in line
    }
    installed = False
    built = False
    for step in steps:
        env = {**workflow.get("env", {}), **job.get("env", {}), **step.get("env", {})}
        for line in step.get("run", "").splitlines():
            line = line.strip()
            if line in installers:
                installed = True
            if line == command:
                assert env["STAGE"] == "${{ matrix.stage }}"
                assert installed, "Install the README-pinned just before building"
                assert not step.get("continue-on-error")
                built = True
    assert built, command


def test_stage_build_workflow_is_scoped_and_outside_gate():
    workflow = stage_workflow()
    for job in workflow["jobs"].values():
        for step in job.get("steps", []):
            assert not re.search(
                r"(?:^|[;&|]\s*)\s*(?:just (?:run|docker (?:run|start|exec))|docker run)\b",
                step.get("run", ""), re.MULTILINE,
            )
    triggers = workflow.get("on", workflow.get(True))
    paths = triggers["pull_request"]["paths"]
    for relevant in ("Dockerfile", "setup.toml", str(WORKFLOW)):
        assert any(fnmatch.fnmatchcase(relevant, pattern) for pattern in paths), relevant
    for unrelated in ("doc/test/TEST.md", "script/ci/stream_smoke_job.sh", "test/gui/test_gui.py"):
        assert not any(fnmatch.fnmatchcase(unrelated, pattern) for pattern in paths), unrelated
    main = yaml.safe_load((ROOT / WORKFLOW.parent / "main.yaml").read_text())
    pending = list(main["jobs"]["gate"]["needs"])
    seen = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        assert name not in {"core-just-build", "core-just-build-no-cache"}
        dependency = main["jobs"][name]
        assert dependency.get("uses") != f"./{WORKFLOW}"
        needs = dependency.get("needs", [])
        pending.extend([needs] if isinstance(needs, str) else needs)
