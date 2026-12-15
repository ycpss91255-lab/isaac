import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
ALLOWED_REPOS = {"isaac", "isaac_ros_io", "base", "template", "omniverse_web_viewer"}
PUBLIC_ALIASES = {"owv", "multi_run", "IsaacSim", "ros1_bridge"}
LINK = re.compile(r"github\.com/ycpss91255-(?:lab|docker)/([A-Za-z0-9_.-]+)")
REFERENCE = re.compile(
    r"(?<![A-Za-z0-9_./-])(?P<org>ycpss91255-(?:lab|docker)/)?"
    r"(?P<repo>[A-Za-z](?:[A-Za-z0-9_.-]*[A-Za-z0-9_])?)#\d+"
)
EXEMPT_PREFIXES = (".base/",)
THIS_FILE = "test/unit/pytest/test_no_private_repo_links.py"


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


def test_tracked_files_reference_only_allowed_repositories_by_issue_number():
    allowed = ALLOWED_REPOS | PUBLIC_ALIASES
    offenders = []
    for name, path in _tracked_files():
        if name == THIS_FILE:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for match in REFERENCE.finditer(text):
            repo = match["repo"]
            if repo in allowed or (not match["org"] and "-" in repo):
                continue
            offenders.append(f"{name}: {len(repo)}-char repository name")
    assert not offenders, "\n".join(sorted(set(offenders)))


def test_reference_pattern_flags_unlisted_names_in_both_spellings():
    flagged = [m["repo"] for m in REFERENCE.finditer(
        "see unlisted_repo#7, ycpss91255-lab/other-repo#8 and isaac#9, pre-isaac#10"
    )]
    assert flagged == ["unlisted_repo", "other-repo", "isaac", "pre-isaac"]


def test_scan_module_holds_no_name_fingerprints():
    source = Path(__file__).read_text(encoding="utf-8")
    assert not re.search(r"\b[0-9a-f]{64}\b", source)
