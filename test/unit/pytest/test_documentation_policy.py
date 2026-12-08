import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]


def test_no_comment_policy_documents_pinned_exceptions():
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    heading = "## 程式碼不加註解"
    assert heading in guide.splitlines()
    section = guide.split(heading + "\n", 1)[1].split("\n## ", 1)[0]
    fixtures = "test/fixtures/official-camera-6.2.0.1/"
    patches = "script/ci/patches/*.patch"
    assert fixtures in section
    assert patches in section
    assert "SHA-256" in section
    assert (ROOT / fixtures).is_dir()
    assert any(path.is_file() for path in ROOT.glob(patches))
    prepare = ROOT / "script/ci/patches/prepare_camera_tests.sh"
    assert "sha256sum --check" in prepare.read_text(encoding="utf-8")


def test_test_files_use_current_repository_paths():
    result = subprocess.run(
        ["git", "grep", "-nF", "src" + "/", "--", "test", "doc/test"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 1, result.stdout or result.stderr
