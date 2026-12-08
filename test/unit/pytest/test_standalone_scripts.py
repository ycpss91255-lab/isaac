import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT_DIR = _REPO_ROOT / "src" / "script"


def test_legacy_script_directory_is_retired():
    assert not _SCRIPT_DIR.exists()


def test_python_sources_do_not_reference_removed_control_extension():
    removed_extension = "dynamic" + "_control"
    result = subprocess.run(
        ["git", "grep", "-nF", removed_extension, "--", "*.py"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1, result.stdout + result.stderr
