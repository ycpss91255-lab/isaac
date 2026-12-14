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
import shutil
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


def test_isaac_recipe_inventory(tmp_path):
    # Ask just to resolve the vendored entry point with no Isaac registry.
    # This also follows optional imports added by future subtree upgrades.
    (tmp_path / ".base").symlink_to(ROOT / ".base")
    (tmp_path / "script").symlink_to(ROOT / ".base/dist/script")
    (tmp_path / "justfile").symlink_to("script/justfile")
    base = listed_recipes(tmp_path)
    actual = listed_recipes(ROOT)
    assert {name: recipes for name, recipes in actual.items() if name not in base} == {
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


@pytest.fixture
def configured_checkout(tmp_path, monkeypatch, native_toml_bridge):
    root = tmp_path / "checkout"
    root.mkdir()
    shutil.copytree(ROOT / "script", root / "script", symlinks=True)
    (root / ".base").symlink_to(ROOT / ".base")
    for name in ("Dockerfile", "justfile", "setup.toml"):
        shutil.copy(ROOT / name, root / name, follow_symlinks=False)

    # The preview prints a Compose command without reading its service graph.
    # Seed only the state needed to operate on this temporary checkout.
    (root / "compose.yaml").write_text("services: {}\n")
    (root / ".env.generated").write_text(
        f"IMAGE_NAME=isaac\nPROJECT_NAME=local-isaac\nWS_PATH={root}\n"
    )
    monkeypatch.setenv("HOME", str(tmp_path))
    return root


@pytest.mark.parametrize("stage", STAGES)
def test_build_preview_selects_stage(configured_checkout, stage):
    result = just(configured_checkout, "docker", "build", "-t", stage, "--dry-run")
    assert result.returncode == 0, result.stderr
    builds = [
        shlex.split(line) for line in result.stdout.splitlines()
        if line.startswith("[dry-run] docker compose ") and " build " in line
    ]
    assert [cmd[-1] for cmd in builds] == [stage], result.stdout


@pytest.fixture
def docker_calls(native_toml_bridge, tmp_path):
    """Record Docker argv without replacing just, a recipe, a wrapper or a hook."""
    log = tmp_path / "calls.jsonl"
    docker = native_toml_bridge / "docker"
    docker.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"with open({str(log)!r}, 'a') as calls:\n"
        "    print(json.dumps(sys.argv[1:]), file=calls)\n"
    )
    docker.chmod(0o755)
    return log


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


def matrix_build_commands(env):
    stage = "${{ matrix.stage }}"
    arguments = {stage, f'"{stage}"', f"'{stage}'"}
    for name, value in env.items():
        if value == stage:
            for variable in (f"${name}", "${" + name + "}"):
                arguments.update((variable, f'"{variable}"'))
    return {f"just docker build -t {argument}" for argument in arguments}


def test_hosted_stage_matrix_builds_with_readme_just():
    workflow = stage_workflow()
    jobs = workflow["jobs"]
    [job] = [job for job in jobs.values() if "stage" in job.get("strategy", {}).get("matrix", {})]
    assert sorted(job["strategy"]["matrix"]["stage"]) == sorted(STAGES)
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
        commands = matrix_build_commands(env)
        for line in step.get("run", "").splitlines():
            line = line.strip()
            if line in installers:
                installed = True
            if line in commands:
                assert installed, "Install the README-pinned just before building"
                assert not step.get("continue-on-error")
                built = True
    assert built, "Expected just docker build -t <matrix stage>"
    for job in jobs.values():
        for step in job.get("steps", []):
            assert not re.search(
                r"(?:^|[;&|]\s*)\s*(?:just (?:run|docker (?:run|start|exec))|docker run)\b",
                step.get("run", ""), re.MULTILINE,
            )


def test_stage_build_workflow_is_scoped_and_outside_gate():
    workflow = stage_workflow()
    triggers = workflow.get("on", workflow.get(True))
    if "pull_request" in triggers:
        paths = (triggers["pull_request"] or {}).get("paths", [])
        for relevant in ("Dockerfile", "setup.toml", str(WORKFLOW)):
            assert any(fnmatch.fnmatchcase(relevant, pattern) for pattern in paths), relevant
        for unrelated in ("doc/test/TEST.md", "script/ci/stream_smoke_job.sh", "test/gui/test_gui.py"):
            assert not any(fnmatch.fnmatchcase(unrelated, pattern) for pattern in paths), unrelated
    else:
        assert "workflow_dispatch" in triggers or "push" in triggers
    main = yaml.safe_load((ROOT / WORKFLOW.parent / "main.yaml").read_text())
    for name in main["jobs"]["gate"]["needs"]:
        assert main["jobs"][name].get("uses") != f"./{WORKFLOW}"
