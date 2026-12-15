import hashlib
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
ALLOWED_REPOS = {"isaac", "isaac_ros_io", "base", "template"}
LINK = re.compile(r"github\.com/ycpss91255-(?:lab|docker)/([A-Za-z0-9_.-]+)")
WITHHELD_NAME_DIGESTS = {
    "e88c3cbfd93e0fafb08d4b582ab53af39758db43a179338e05a7a42e933d552b",
    "60b02680d21f8d5d3a3259801b53afe9e299750baf9d423c917e8166d7cd0ac3",
    "ef6c5cb09c1462e4ece64c7891bf79a5673528d709a6aef23739e8e9e3b0ba14",
    "8995d4e135d25a7392df20653744b6dc3a009f388f4cd6bde636ef14bac27cca",
    "9ef94f8258f82f90b82634e6aaefea9c60af207c9f09a93f308d6963c59cfe72",
    "a4312e4b835daebaa97efd3063926dd8b0a720114844bade201c9867f34a2bd1",
    "8c3d3abca63b59b79c94b185ee191fadef2ec8e5d492cde3c434861780940384",
    "f9df081e7f21658d9697730556f1c4626e46fb09b6530e5c0a2e6d5fd042ac3c",
    "f33d297bdc8750df3d2f32deeda054dade182a2fc0ba64a8c785c729b8e2d651",
    "ced57d0d0b6b066296d39f9d892ab6bce9ac84bf4ffd50d72b9b757609e81ea7",
}
WORD = re.compile(r"[A-Za-z0-9_-]+")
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


def test_tracked_files_do_not_name_withheld_repositories():
    offenders = []
    for name, path in _tracked_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for word in set(WORD.findall(text)):
            digest = hashlib.sha256(word.lower().encode()).hexdigest()
            if digest in WITHHELD_NAME_DIGESTS:
                offenders.append(f"{name}: withheld repository name ({len(word)} chars)")
    assert not offenders, "\n".join(sorted(set(offenders)))
