import importlib
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_FRAMEWORK_DIR = Path(__file__).resolve().parents[3] / "framework"
sys.path.insert(0, str(_FRAMEWORK_DIR))

_ISAAC_TOP_LEVEL = ("omni", "pxr", "isaacsim")

_DEVKIT_MODULES = (
    "isaac_devkit",
    "isaac_devkit.exceptions",
    "isaac_devkit.usd_model",
    "isaac_devkit.scene",
    "isaac_devkit.driver",
    "isaac_devkit.output_hub",
    "isaac_devkit.output",
    "isaac_devkit.output_python",
)


def _leaked_isaac_modules():
    return sorted(
        name
        for name in sys.modules
        if name.partition(".")[0] in _ISAAC_TOP_LEVEL
    )


@pytest.mark.parametrize("module_name", _DEVKIT_MODULES)
def test_hosted_import_leaves_sys_modules_isaac_free(module_name):
    module = importlib.import_module(module_name)
    assert module is not None

    leaked = _leaked_isaac_modules()
    assert leaked == [], (
        f"hosted import of {module_name!r} leaked Isaac modules into "
        f"sys.modules: {leaked}; every omni/pxr/isaacsim import must be "
        "function-local (ADR-0017 section 8)"
    )
