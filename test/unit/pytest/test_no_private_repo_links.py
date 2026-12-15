import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
ALLOWED_REPOS = {"isaac", "isaac_ros_io", "base", "template"}
LINK = re.compile(r"github\.com/ycpss91255-(?:lab|docker)/([A-Za-z0-9_.-]+)")
PENDING_PREFIXES = (".base/",)
PENDING_FILES = {
    "README.md",
    "doc/README.zh-TW.md",
    "doc/README.zh-CN.md",
    "doc/README.ja.md",
    "doc/operations.md",
    "doc/operations.zh-TW.md",
    "doc/operations.zh-CN.md",
    "doc/operations.ja.md",
    "setup.isaac_sample.toml",
}


def _tracked_files():
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True,
    ).stdout.decode("utf-8")
    for name in filter(None, out.split("\0")):
        if name in PENDING_FILES or name.startswith(PENDING_PREFIXES):
            continue
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            continue
        yield name, path


def test_tracked_files_link_only_to_allowed_repositories():
    offenders = []
    for name, path in _tracked_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for repo in LINK.findall(text):
            repo = repo.removesuffix(".git")
            if repo not in ALLOWED_REPOS:
                offenders.append(f"{name}: {len(repo)}-char repository name")
    assert not offenders, "\n".join(sorted(set(offenders)))
