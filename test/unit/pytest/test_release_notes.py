import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "script/ci/release_notes.py"
WORKFLOW = ROOT / ".github/workflows/main.yaml"
CHANGELOG = ROOT / "doc/changelog/CHANGELOG.md"
BODY_LIMIT = 120000

SAMPLE = """# Changelog

## [Unreleased]

- pending change

## [1.2.0] - TBD

- twelve change

### Fixed

- twelve fix

## [1.1.0] - 2026-01-01

- eleven change
"""


def _run(version, changelog):
    return subprocess.run(
        [sys.executable, str(SCRIPT), version, str(changelog)],
        capture_output=True, text=True, check=False,
    )


@pytest.fixture
def changelog(tmp_path):
    path = tmp_path / "CHANGELOG.md"
    path.write_text(SAMPLE, encoding="utf-8")
    return path


def test_formal_tag_returns_only_its_section(changelog):
    result = _run("v1.2.0", changelog)
    assert result.returncode == 0, result.stderr
    assert "twelve change" in result.stdout
    assert "twelve fix" in result.stdout
    assert "eleven change" not in result.stdout
    assert "pending change" not in result.stdout


def test_section_heading_is_not_repeated_in_the_body(changelog):
    assert "## [1.2.0]" not in _run("v1.2.0", changelog).stdout


@pytest.mark.parametrize("tag", ["v1.2.0-rc1", "v1.2.0-rc12"])
def test_rc_tag_uses_the_section_of_its_base_version(changelog, tag):
    result = _run(tag, changelog)
    assert result.returncode == 0, result.stderr
    assert "twelve change" in result.stdout
    assert "eleven change" not in result.stdout


def test_missing_version_falls_back_to_unreleased(changelog):
    result = _run("v1.3.0-rc1", changelog)
    assert result.returncode == 0, result.stderr
    assert "pending change" in result.stdout
    assert "twelve change" not in result.stdout


def test_no_section_and_no_unreleased_fails(tmp_path):
    path = tmp_path / "CHANGELOG.md"
    path.write_text("# Changelog\n\n## [1.1.0] - 2026-01-01\n\n- eleven change\n", encoding="utf-8")
    result = _run("v1.3.0", path)
    assert result.returncode == 1
    assert not result.stdout
    assert "1.3.0" in result.stderr


def test_empty_section_fails(tmp_path):
    path = tmp_path / "CHANGELOG.md"
    path.write_text("# Changelog\n\n## [1.2.0] - TBD\n\n## [1.1.0] - 2026-01-01\n\n- x\n", encoding="utf-8")
    assert _run("v1.2.0", path).returncode == 1


def test_oversized_section_is_cut_at_a_line_boundary_with_a_notice(tmp_path):
    path = tmp_path / "CHANGELOG.md"
    lines = [f"- entry number {n}" for n in range(20000)]
    path.write_text("## [1.2.0] - TBD\n\n" + "\n".join(lines) + "\n\n## [1.1.0] - 2026-01-01\n\n- old\n", encoding="utf-8")
    result = _run("v1.2.0", path)
    assert result.returncode == 0, result.stderr
    assert len(result.stdout) <= BODY_LIMIT
    assert "Truncated" in result.stdout.splitlines()[-1]
    body_lines = result.stdout.splitlines()[:-2]
    assert body_lines == lines[: len(body_lines)]
    assert "- old" not in result.stdout


@pytest.mark.parametrize("bad", ["", "1.2", "latest", "v1.2"])
def test_unreadable_version_fails(changelog, bad):
    assert _run(bad, changelog).returncode == 1


def test_repository_changelog_release_body_fits_and_excludes_history():
    result = _run("v1.0.0", CHANGELOG)
    assert result.returncode == 0, result.stderr
    assert 0 < len(result.stdout) <= BODY_LIMIT
    assert "## [0.0.2]" not in result.stdout
    assert "## [Unreleased]" not in result.stdout


def test_repository_changelog_section_is_shorter_than_the_body_limit():
    text = CHANGELOG.read_text(encoding="utf-8")
    start = text.index("## [1.0.0]")
    end = text.index("\n## [", start + 1)
    body = text[start:end].strip()
    assert len(body) < BODY_LIMIT, f"[1.0.0] has {len(body)} characters, limit {BODY_LIMIT}"


def test_release_candidate_notes_are_not_truncated_and_keep_the_docs_section():
    result = _run("v1.0.0-rc2", CHANGELOG)
    assert result.returncode == 0, result.stderr
    assert "Truncated to fit" not in result.stdout
    assert "### Docs" in result.stdout


def test_release_job_publishes_the_extracted_notes_not_the_whole_changelog():
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["release"]["steps"]
    publish = next(s for s in steps if str(s.get("uses", "")).startswith("softprops/action-gh-release"))
    body_path = publish["with"]["body_path"]
    assert "CHANGELOG" not in body_path
    producer = [s for s in steps if "script/ci/release_notes.py" in s.get("run", "")]
    assert len(producer) == 1
    assert steps.index(producer[0]) < steps.index(publish)
    assert "release-notes" in body_path
    assert body_path.split("/")[-1] in producer[0]["run"]
