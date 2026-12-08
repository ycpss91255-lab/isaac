import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
HELPER = ROOT / "script/ci/git_common_mount.sh"


@pytest.fixture
def clone(tmp_path):
    origin = tmp_path / "origin"
    repo = tmp_path / "clone"
    subprocess.run(["git", "init", origin], check=True)
    subprocess.run(
        [
            "git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "--allow-empty", "-m", "Initial commit",
        ],
        cwd=origin,
        check=True,
    )
    subprocess.run(["git", "clone", origin, repo], check=True)
    return repo


def mount_output(repo):
    return subprocess.check_output(["bash", HELPER, repo], cwd=repo.parent, text=True)


def test_normal_clone_needs_no_extra_mount(clone):
    assert mount_output(clone) == ""


def test_worktree_mounts_common_git_dir_at_same_path(clone, tmp_path):
    worktree = tmp_path / "worktree"
    subprocess.run(["git", "worktree", "add", "--detach", worktree], cwd=clone, check=True)

    common_dir = (clone / ".git").resolve()
    mount = f"{common_dir}:{common_dir}"
    assert shlex.split(mount_output(worktree)) in (["-v", mount], ["-v", f"{mount}:ro"])


def test_both_baseline_runs_mount_worktree_git_metadata(clone, tmp_path, monkeypatch):
    worktree = tmp_path / "worktree"
    subprocess.run(["git", "worktree", "add", "--detach", worktree], cwd=clone, check=True)
    for path in ("test/assert_pytest_baseline.sh", "script/ci/git_common_mount.sh"):
        target = worktree / path
        target.parent.mkdir(parents=True)
        shutil.copy2(ROOT / path, target)
    (worktree / "test/pytest-baseline.txt").write_text(
        "HOSTED_UNIT_BASELINE = 1\nHOSTED_UNIT_BASELINE_CORE = 1\n"
    )

    docker = tmp_path / "docker"
    docker.write_text(
        "#!/usr/bin/env python3\n"
        "import json\n"
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:sys.argv.index(os.environ['PY_IMAGE'])]\n"
        "mounts = [value for flag, value in zip(args, args[1:]) if flag == '-v']\n"
        "with open(os.environ['MOUNT_LOG'], 'a') as log:\n"
        "    print(json.dumps(mounts), file=log)\n"
        "print('total 1\\ncore 1')\n"
    )
    docker.chmod(0o755)
    log = tmp_path / "mounts.jsonl"
    monkeypatch.setenv("MOUNT_LOG", str(log))
    monkeypatch.setenv("PY_IMAGE", "test-image")
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")

    subprocess.run(["bash", "test/assert_pytest_baseline.sh", "--group", "core"],
                   cwd=worktree, check=True)
    executions = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(executions) == 2
    common = clone / ".git"
    for mounts in executions:
        assert {f"{common}:{common}", f"{common}:{common}:ro"}.intersection(mounts)
