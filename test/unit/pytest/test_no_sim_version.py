"""Guard the removal of the devkit's sim version helper (isaac#593)."""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

_THIS_FILE = Path(__file__).resolve()
_ROOT = _THIS_FILE.parents[3]
_FRAMEWORK_DIR = _ROOT / "framework"
sys.path.insert(0, str(_FRAMEWORK_DIR))

import isaac_devkit  # noqa: E402

pytestmark = pytest.mark.core


def test_sim_version_module_is_absent():
    with pytest.raises(ModuleNotFoundError) as exc_info:
        importlib.import_module("isaac_devkit.sim_version")
    assert exc_info.value.name == "isaac_devkit.sim_version"


def test_sim_version_file_is_absent():
    assert not (_FRAMEWORK_DIR / "isaac_devkit" / "sim_version.py").exists()


def test_sources_do_not_reference_sim_version():
    result = subprocess.run(
        [
            "git", "grep", "-n", "-w", "-F",
            "-e", "isaac_sim_version",
            "-e", "isaac_devkit.sim_version",
            "--", "framework/*.py", "test/*.py",
            f":(exclude){_THIS_FILE.relative_to(_ROOT).as_posix()}",
        ],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    # git grep exits with 1 when it finds no matches.
    assert result.returncode == 1, result.stderr or result.stdout


def test_package_does_not_export_isaac_sim_version():
    assert not hasattr(isaac_devkit, "isaac_sim_version")
