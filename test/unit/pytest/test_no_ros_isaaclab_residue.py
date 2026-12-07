"""Guard active files against references to retired guides and dependencies."""

import os
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

_ROOT = Path(__file__).resolve().parents[3]
_DOCS = _ROOT / "src" / "doc"
_RETIRED_GUIDE = _DOCS / ("action_graph_" + "setup.md")
_CONVERGENCE_PRD_STEM = "PRD-template-" + "convergence"


def test_convergence_prd_draft_is_absent():
    draft = _ROOT / "doc" / (_CONVERGENCE_PRD_STEM + ".draft.md")
    assert not draft.exists()


def test_no_tracked_file_references_convergence_prd_draft():
    skipped_files = {Path("doc/changelog/CHANGELOG.md"), Path("doc/test/TEST.md")}
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", ".", ":(exclude).base"], cwd=_ROOT
    )
    references = []
    for name in os.fsdecode(tracked).split("\0"):
        if not name:
            continue
        relative_path = Path(name)
        path = _ROOT / relative_path
        if relative_path in skipped_files or not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        if _CONVERGENCE_PRD_STEM in content:
            references.append(relative_path)
    assert not references, sorted(references)


def test_action_graph_guide_is_absent():
    assert not _RETIRED_GUIDE.exists()


def test_rc1_checklist_identifies_the_current_driver_launcher():
    checklist = (_ROOT / "doc/v1.0.0-rc1-acceptance.md").read_text(encoding="utf-8")
    assert "AppLauncher" not in checklist
    assert "isaacsim.SimulationApp" in checklist


def test_active_docs_and_readmes_do_not_reference_action_graph_guide():
    skipped_names = {".git", ".base", "node_modules"}
    skipped_dirs = {_DOCS / "adr", _ROOT / "doc/changelog"}
    skipped_files = {
        _ROOT / "doc/test/TEST.md",
        _ROOT / "test/pytest-baseline.txt",
        Path(__file__).resolve(),
        _RETIRED_GUIDE,
    }
    references = []
    for directory, dirs, files in os.walk(_ROOT):
        parent = Path(directory)
        dirs[:] = [
            name
            for name in dirs
            if name not in skipped_names and parent / name not in skipped_dirs
        ]
        for name in files:
            path = parent / name
            if name in skipped_names or path in skipped_files or not path.is_file():
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if _RETIRED_GUIDE.name in content:
                references.append(path.relative_to(_ROOT))
    assert not references, sorted(references)


@pytest.mark.parametrize(
    "relative_path",
    [
        "src/script/standalone_common.py",
        "test/integration/no_ros/README.md",
    ],
)
def test_active_files_have_no_ros_or_isaac_lab_terms(relative_path):
    terms = (
        "rcl" + "py",
        "isaacsim." + "ros2",
        "isaac" + "lab",
        "isaac" + "_lab",
        "omni." + "isaac.",
    )
    pattern = re.compile("|".join(map(re.escape, terms)), re.IGNORECASE)
    content = (_ROOT / relative_path).read_text(encoding="utf-8")
    assert not pattern.findall(content)


def test_image_smoke_omits_ros_extension():
    smoke = _ROOT / "test/bats/smoke/isaac_smoke.bats"
    extension = "isaacsim." + "ros2"
    assert extension not in smoke.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "relative_path",
    ["script/ci/uid_matrix.sh", "test/bats/smoke/uid_matrix_spec.bats"],
)
def test_uid_matrix_omits_lab_path(relative_path):
    variable = "ISAAC" + "LAB_PATH"
    assert variable not in (_ROOT / relative_path).read_text(encoding="utf-8")
