import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
ALLOWED_REPOS = {"isaac", "isaac_ros_io", "base", "template", "omniverse_web_viewer"}
LINK = re.compile(r"github\.com/ycpss91255-(?:lab|docker)/([A-Za-z0-9_.-]+)")
EXEMPT_PREFIXES = (".base/",)


def _tracked_files():
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True,
    ).stdout.decode("utf-8")
    for name in filter(None, out.split("\0")):
        if name.startswith(EXEMPT_PREFIXES):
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


def test_scan_module_holds_no_name_fingerprints():
    source = Path(__file__).read_text(encoding="utf-8")
    assert not re.search(r"\b[0-9a-f]{64}\b", source)
