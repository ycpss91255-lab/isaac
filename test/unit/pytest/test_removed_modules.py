"""Guard against reintroducing the ROS-era devkit helpers (#593)."""

import importlib.util
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

FRAMEWORK = Path(__file__).resolve().parents[3] / "framework"
sys.path.insert(0, str(FRAMEWORK))
REMOVED_MODULES = ("buffers", "stamp")


@pytest.mark.parametrize("module", REMOVED_MODULES)
def test_module_file_removed(module):
    assert not (FRAMEWORK / "isaac_devkit" / f"{module}.py").exists()


@pytest.mark.parametrize("module", REMOVED_MODULES)
def test_module_spec_absent(module):
    assert importlib.util.find_spec(f"isaac_devkit.{module}") is None
