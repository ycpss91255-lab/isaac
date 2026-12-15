import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
PYPROJECT = ROOT / "framework/pyproject.toml"
INIT = ROOT / "framework/isaac_devkit/__init__.py"
EXPECTED = "1.0.0"


def _pyproject_version():
    match = re.search(r'^version = "([^"]+)"', PYPROJECT.read_text(), re.M)
    assert match, "framework/pyproject.toml has no version line"
    return match.group(1)


def _init_version():
    match = re.search(r'^__version__ = "([^"]+)"', INIT.read_text(), re.M)
    assert match, "framework/isaac_devkit/__init__.py has no __version__"
    return match.group(1)


def test_pyproject_version_is_release_version():
    assert _pyproject_version() == EXPECTED


def test_package_version_is_release_version():
    assert _init_version() == EXPECTED


def test_pyproject_and_package_versions_match():
    assert _pyproject_version() == _init_version()
