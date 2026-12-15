import importlib
import pkgutil
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_FRAMEWORK_DIR = Path(__file__).resolve().parents[3] / "framework"
sys.path.insert(0, str(_FRAMEWORK_DIR))

_ISAAC_TOP_LEVEL = ("omni", "pxr", "isaacsim")

_DEVKIT_MODULES = (
    "isaac_devkit",
    *(module.name for module in pkgutil.iter_modules(
        [str(_FRAMEWORK_DIR / "isaac_devkit")], prefix="isaac_devkit."
    )),
)


def _leaked_isaac_modules():
    return sorted(
        name
        for name in sys.modules
        if name.partition(".")[0] in _ISAAC_TOP_LEVEL
    )


def test_devkit_modules_include_scene_and_sensor_modules():
    assert {
        "isaac_devkit.default_driver",
        "isaac_devkit.run_scene",
        "isaac_devkit.scene_ground",
        "isaac_devkit.scene_outputs",
        "isaac_devkit.sensor_dispatch",
    }.issubset(_DEVKIT_MODULES)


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
