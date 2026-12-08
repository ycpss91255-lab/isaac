import os
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

REPO_ROOT = Path(__file__).resolve().parents[3]
REMOVED_FILES = (
    ".github/workflows/publish-stream-source.yaml",
    "src/script/stream_source_producer.py",
    "script/ci/producer_smoke.sh",
    "script/ci/publish_stream_source.sh",
    "script/ci/sync_producer_versions.py",
    "test/unit/pytest/test_stream_source_producer.py",
    "test/unit/pytest/test_producer_versions.py",
)


@pytest.mark.parametrize("path", REMOVED_FILES)
def test_producer_file_removed(path):
    assert not os.path.lexists(REPO_ROOT / path)


def test_dockerfile_has_no_producer_stage():
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert not re.search(r"^[ \t]*FROM[ \t]+[^\n]*\bAS[ \t]+producer\b", dockerfile, re.I | re.M)


def test_dockerfile_comments_do_not_list_producer():
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    for line in dockerfile.splitlines():
        if line.lstrip().startswith("#"):
            assert not re.search(r"\bproducer\b", line, re.I), line


@pytest.mark.parametrize(
    "path",
    ["README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md"],
)
def test_readme_has_no_producer_version_block(path):
    readme = (REPO_ROOT / path).read_text(encoding="utf-8")
    assert "<!-- producer-versions:start -->" not in readme
    assert "<!-- producer-versions:end -->" not in readme


@pytest.mark.parametrize("path", [
    "src/README.md", "src/doc/readme/README.zh-TW.md",
    "src/doc/readme/README.zh-CN.md", "src/doc/readme/README.ja.md",
])
def test_workspace_readme_omits_retired_checkerboard(path):
    text = (REPO_ROOT / path).read_text(encoding="utf-8")
    assert "12×12" not in text
    assert "ViewportManager.set_camera_view" not in text


def test_setup_has_no_producer_stage():
    assert "stage:producer" not in (REPO_ROOT / "setup.toml").read_text(encoding="utf-8")


def test_main_workflow_has_no_producer_version_check():
    workflow = REPO_ROOT / ".github/workflows/main.yaml"
    assert "sync_producer_versions" not in workflow.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "path",
    [
        "script/ci/changed_groups.py",
        "script/ci/lint_workflow_names.py",
        "test/unit/pytest/test_workflow_pins.py",
        "test/bats/smoke/workflow_pin_spec.bats",
        ".github/dependabot.yml",
    ],
)
def test_ci_has_no_removed_file_references(path):
    content = (REPO_ROOT / path).read_text(encoding="utf-8")
    for removed in REMOVED_FILES:
        assert Path(removed).stem not in content


def test_architecture_overview_has_no_producer_stage():
    overview = REPO_ROOT / "doc/arch/overview.html"
    assert "producer" not in overview.read_text(encoding="utf-8").casefold()


def test_no_tracked_producer_references():
    result = subprocess.run(
        [
            "git", "grep", "-n", "-i", "-E",
            "stream_source_producer|isaac-stream-source|AS producer|publish-stream-source",
            "--", ".",
            ":(exclude)doc/changelog/CHANGELOG.md",
            ":(exclude)doc/adr/**",
            ":(exclude)doc/workflow-naming.md",
            f":(exclude){Path(__file__).resolve().relative_to(REPO_ROOT).as_posix()}",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1, result.stdout + result.stderr
