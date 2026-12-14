import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = Path("script/ci/readme_dev_commands.sh")
JOB = "docs-readme-dev-commands"
BADGE = Path("doc/badge/coverage.svg")
EXISTING_BADGE = "existing release badge\n"

COMMANDS_BEFORE_BADGE = [
    ["--list", "--list-submodules"],
    ["setup", "slug"],
    ["docker", "setup", "apply"],
    ["docker", "build"],
    ["docker", "run", "-d"],
    ["docker", "exec", "bash", "-lc", "true"],
    ["docker", "stop"],
    ["test"],
    ["test", "hosted"],
]

# These recipes let real just run in hosted pytest without a Docker daemon.
JUSTFILES = {
    "justfile": ("mod setup 'setup.just'\nmod docker 'docker.just'\nmod test 'test.just'\n"
                 "mod run 'run.just'\nmod base 'base.just'\nmod template 'template.just'\n"),
    "run.just": "scene:\n    @true\nstream:\n    @true\n",
    "base.just": "help:\n    @true\n",
    "template.just": "help:\n    @true\n",
    "setup.just": "slug:\n    @true\n",
    "docker.just": """\
setup +args:
    @true
build *args:
    @true
run +args:
    @true
exec +args:
    @true
stop:
    @true
""",
    "test.just": """\
default:
    @printf '%s\\n' "$README_CI_DEFAULT_LOG"
hosted:
    @printf '%s\\n' "$README_CI_HOSTED_LOG"; exit "$README_CI_HOSTED_EXIT"
coverage-badge version:
    @if [ "$README_CI_WRITE_BADGE" = 1 ]; then mkdir -p doc/badge && printf 'new badge\\n' > doc/badge/coverage.svg; fi
""",
}

JUST_TRACER = """\
#!/usr/bin/env python3
import json
import os
import sys

if sys.argv[1:] != ["--version"]:
    with open(os.environ["README_CI_CALLS"], "a") as log:
        print(json.dumps([os.getcwd(), sys.argv[1:]]), file=log)
just = os.environ["README_CI_REAL_JUST"]
os.execv(just, [just, *sys.argv[1:]])
"""


@pytest.fixture(scope="module")
def jobs():
    return yaml.safe_load((ROOT / ".github/workflows/main.yaml").read_text())["jobs"]


def test_cpu_job_runs_acceptance_after_checkout_and_propagates_failure(jobs):
    assert JOB in jobs
    job = jobs[JOB]
    runner = job["runs-on"]
    labels = runner.get("labels", []) if isinstance(runner, dict) else runner
    assert labels == "ubuntu-latest" or (
        isinstance(labels, list) and {"self-hosted", "cpu"} <= set(labels)
    )
    assert not job.get("continue-on-error")

    checkout, = [
        i for i, step in enumerate(job["steps"])
        if step.get("uses", "").startswith("actions/checkout@") and "if" not in step
    ]
    acceptance, = [
        i for i, step in enumerate(job["steps"])
        if step.get("run", "").strip() == f"bash {SCRIPT.as_posix()}"
    ]
    assert checkout < acceptance
    step = job["steps"][acceptance]
    assert "if" not in step
    assert not step.get("continue-on-error")


def test_only_gate_waits_for_the_readme_job(jobs):
    dependents = set()
    for name, job in jobs.items():
        needs = job.get("needs", [])
        if JOB in ([needs] if isinstance(needs, str) else needs):
            dependents.add(name)
    assert dependents == {"gate"}


def test_full_release_gate_rejects_a_missing_readme_job_result(jobs):
    needs = {name: {"result": "success"} for name in jobs["gate"]["needs"] if name != JOB}
    needs["changes"]["outputs"] = {"release_lane": "full"}
    result = subprocess.run(
        [sys.executable, ROOT / "script/ci/gate_result.py"],
        env={"NEEDS_JSON": json.dumps(needs)}, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"FAIL {JOB}: missing" in result.stdout


def test_test_guide_documents_the_readme_ci_job():
    guide = (ROOT / "doc/test/TEST.md").read_text()
    assert any(
        f"`{JOB}`" in paragraph and "`just test hosted`" in paragraph
        for paragraph in guide.split("\n\n")
    )


def _run_acceptance(
    tmp_path, *, readme=None, baseline=17, hosted_log=None, hosted_exit=0, default_log=None, write_badge=True,
):
    assert (ROOT / SCRIPT).is_file(), f"CI entry point is missing: {SCRIPT}"
    just = shutil.which("just")
    assert just, "hosted pytest must install the real just executable"

    checkout = tmp_path / "checkout"
    files = {
        **JUSTFILES,
        "README.md": (ROOT / "README.md").read_text() if readme is None else readme,
        "test/pytest-baseline.txt": f"HOSTED_UNIT_BASELINE = {baseline}\nHOSTED_UNIT_BASELINE_DOCS = 5\n",
        BADGE: EXISTING_BADGE,
    }
    for relative, content in files.items():
        path = checkout / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    (checkout / SCRIPT).parent.mkdir(parents=True)
    shutil.copy2(ROOT / SCRIPT, checkout / SCRIPT)

    # Snapshot only the fixture so the runner can use git worktree add --detach for the badge checkout.
    for args in (
        ["init", "-q"], ["add", "."],
        ["-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "Fixture"],
    ):
        subprocess.run(["git", *args], cwd=checkout, check=True, capture_output=True)

    # Trace the full argv, including any flags before a recipe name, then forward it to just.
    tracer = tmp_path / "bin/just"
    tracer.parent.mkdir()
    tracer.write_text(JUST_TRACER)
    tracer.chmod(0o755)
    calls_file = tmp_path / "just-calls.jsonl"
    result = subprocess.run(
        ["bash", SCRIPT], cwd=checkout, stdin=subprocess.DEVNULL,
        env={
            "PATH": f"{tracer.parent}{os.pathsep}{os.environ['PATH']}",
            "DOCKER_HOST": f"unix://{tmp_path / 'no-docker.sock'}",
            "README_CI_REAL_JUST": str(Path(just).absolute()),
            "README_CI_CALLS": str(calls_file),
            "README_CI_DEFAULT_LOG": (
                f"hosted-unit collected = {baseline}" if default_log is None else default_log
            ),
            "README_CI_HOSTED_LOG": (
                f"hosted-unit baseline = {baseline}\n"
                + (f"hosted-unit collected = {baseline}" if hosted_log is None else hosted_log)
            ),
            "README_CI_HOSTED_EXIT": str(hosted_exit),
            "README_CI_WRITE_BADGE": str(int(write_badge)),
        },
        capture_output=True, text=True, check=False, timeout=30,
    )
    calls = []
    if calls_file.exists():
        calls = [json.loads(line) for line in calls_file.read_text().splitlines()]
    return result, checkout, calls


@pytest.mark.parametrize("baseline", [17, 29])
def test_acceptance_invokes_the_exact_commands_in_order_and_isolates_the_badge(tmp_path, baseline):
    result, checkout, calls = _run_acceptance(tmp_path, baseline=baseline)
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(calls) == len(COMMANDS_BEFORE_BADGE) + 1, calls
    *before_badge, (badge_dir, badge_args) = calls
    assert [args for _, args in before_badge] == COMMANDS_BEFORE_BADGE
    assert len(badge_args) == 3 and badge_args[:2] == ["test", "coverage-badge"]
    assert badge_args[2] and badge_args[2] != "v1.0.0"
    assert Path(badge_dir).resolve() != checkout.resolve()
    assert (checkout / BADGE).read_text() == EXISTING_BADGE


@pytest.mark.parametrize("missing", [
    "just docker build", "just docker run -d", "just docker exec bash",
    "`just test`", "just test hosted", "just test coverage-badge",
])
def test_acceptance_detects_commands_missing_from_development_section(tmp_path, missing):
    readme = (ROOT / "README.md").read_text()
    heading = "\n## Development and tests\n"
    before, section = readme.split(heading, 1)
    section, after = section.split("\n## ", 1)
    assert missing in section
    changed = before + heading + section.replace(missing, "") + "\n## " + after
    changed += f"\n```bash\n{missing}\n```\n"
    result, _, _ = _run_acceptance(tmp_path, readme=changed)
    assert result.returncode != 0
    assert missing.strip("`") in result.stdout + result.stderr


@pytest.mark.parametrize(("log", "exit_code"), [
    ("hosted-unit collected = 17", 7),
    ("hosted-unit collected = 16", 0),
    ("hosted-unit collected = 18", 0),
    ("no collection result", 0),
], ids=["hosted-failed", "under-count", "over-count", "missing-count"])
def test_acceptance_rejects_failed_hosted_or_wrong_collection_count(tmp_path, log, exit_code):
    result, _, calls = _run_acceptance(tmp_path, hosted_log=log, hosted_exit=exit_code)
    assert [args for _, args in calls] == COMMANDS_BEFORE_BADGE
    assert result.returncode != 0, result.stdout + result.stderr


def test_acceptance_rejects_successful_badge_command_without_new_file(tmp_path):
    result, checkout, calls = _run_acceptance(tmp_path, write_badge=False)
    assert calls[-1][1][:2] == ["test", "coverage-badge"]
    assert result.returncode != 0, result.stdout + result.stderr
    assert (checkout / BADGE).read_text() == EXISTING_BADGE


def test_acceptance_rejects_wrong_default_collection_count(tmp_path):
    result, _, calls = _run_acceptance(tmp_path, default_log="hosted-unit collected = 16")
    assert [args for _, args in calls] == COMMANDS_BEFORE_BADGE
    assert result.returncode != 0
    assert "got 16" in result.stderr


def test_acceptance_rejects_missing_recipe_in_listing(tmp_path, monkeypatch):
    monkeypatch.setitem(JUSTFILES, "run.just", "stream:\n    @true\n")
    result, _, calls = _run_acceptance(tmp_path)
    assert [args for _, args in calls] == [["--list", "--list-submodules"]]
    assert result.returncode != 0
