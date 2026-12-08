"""Local hosted selection and push rejection against a filesystem remote."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core
ROOT = Path(__file__).resolve().parents[3]
GROUPS = {"core", "docs", "gui", "headless", "stream"}


def git(repo, *args, check=True):
    return subprocess.run(
        ["git", *args], cwd=repo, check=check, capture_output=True, text=True
    )


@pytest.fixture
def repo(tmp_path, monkeypatch):
    remote = tmp_path / "remote.git"
    repo = tmp_path / "clone"
    git(tmp_path, "init", "--bare", "-b", "main", str(remote))
    git(tmp_path, "clone", str(remote), str(repo))
    git(repo, "config", "user.name", "Fixture")
    git(repo, "config", "user.email", "fixture@example.org")
    git(repo, "config", "core.hooksPath", ".githooks")

    # Copy the checkout's command and hook, including the absent-hook red case.
    shutil.copytree(ROOT / "script", repo / "script", symlinks=True)
    if (ROOT / ".githooks").is_dir():
        shutil.copytree(ROOT / ".githooks", repo / ".githooks")
    (repo / "test").mkdir()
    # Stand in for the hosted baseline at its public --group interface.
    baseline = repo / "test/assert_pytest_baseline.sh"
    baseline.write_text(
        "#!/bin/sh\nset -eu\n"
        "if [ \"$#\" -gt 0 ]; then test \"$1\" = --group; shift; "
        "else set -- core docs gui headless stream; fi\n"
        "for group do echo \"ran $group\"; test ! -f \"fail-$group\" || exit 19; done\n"
    )
    baseline.chmod(0o755)
    (repo / "framework/isaac_devkit").mkdir(parents=True)
    (repo / "framework/isaac_devkit/driver.py").touch()
    (repo / "framework/pyproject.toml").touch()

    # Already inside the hosted container. Run the selector without a daemon.
    docker = tmp_path / "docker"
    docker.write_text(
        "#!/bin/sh\nset -eu\nwhile [ \"$1\" != fixture-image ]; do shift; done\n"
        "shift\nexec \"$@\"\n"
    )
    docker.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("PY_IMAGE", "fixture-image")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "baseline")
    git(repo, "-c", "core.hooksPath=/dev/null", "push", "-u", "origin", "main")
    git(repo, "switch", "-c", "topic")
    return repo


@pytest.mark.parametrize(
    ("mode", "path", "expected"),
    [
        ("--changed", "notes.md", {"docs"}),
        ("--changed", "script/host_yaml.sh", {"docs", "stream"}),
        ("--changed", "Dockerfile", GROUPS),
        ("--all", "notes.md", GROUPS),
    ],
)
def test_local_selection(repo, mode, path, expected):
    with (repo / path).open("a") as changed:
        changed.write("# topic\n")
    git(repo, "add", path)
    git(repo, "commit", "-m", "topic change")
    result = subprocess.run(
        ["bash", "script/test", mode], cwd=repo, text=True, capture_output=True, check=False
    )
    assert result.returncode == 0, result.stderr
    executed = {line[4:] for line in result.stdout.splitlines() if line.startswith("ran ")}
    assert executed == expected


@pytest.mark.parametrize("failure", ["lint", "test", None])
def test_push_checks_the_outgoing_commit(repo, failure):
    notes = repo / "notes.md"
    notes.write_text("text  \n" if failure == "lint" else "text\n")
    if failure == "test":
        (repo / "fail-docs").touch()
    git(repo, "add", ".")
    git(repo, "commit", "-m", "outgoing commit")
    outgoing = git(repo, "rev-parse", "HEAD").stdout.strip()
    # The checked-out main branch is clean even when the outgoing topic is bad.
    git(repo, "switch", "main")
    push = git(repo, "push", "origin", "topic", check=False)
    remote_ref = git(repo, "ls-remote", "origin", "refs/heads/topic").stdout
    if failure:
        assert push.returncode != 0, "git accepted the failing commit"
        assert not remote_ref
        diagnostic = "trailing whitespace" if failure == "lint" else "ran docs"
        assert diagnostic in push.stdout + push.stderr
    else:
        assert push.returncode == 0, push.stderr
        assert outgoing in remote_ref
        assert "ran docs" in push.stdout + push.stderr
