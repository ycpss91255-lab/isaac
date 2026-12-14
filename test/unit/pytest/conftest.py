import importlib.util
import os
import shutil
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

_spec = importlib.util.spec_from_file_location(
    "group_markers", Path(__file__).resolve().parents[2] / "group_markers.py"
)
_markers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_markers)

pytest_configure = _markers.pytest_configure
pytest_collection_modifyitems = _markers.pytest_collection_modifyitems


@pytest.fixture
def native_toml_bridge(tmp_path, monkeypatch):
    """Make the shipped parser available in the daemon-free hosted image."""
    root = Path(__file__).resolve().parents[3]
    bridge = tmp_path / "bin/toml-bridge"
    bridge.parent.mkdir()
    shutil.copy(root / ".base/dockerfile/toml_bridge.py", bridge)
    bridge.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bridge.parent}:{os.environ['PATH']}")
    return bridge.parent


@pytest.fixture
def stub_module(monkeypatch):
    modules = {}

    def install(name):
        if name not in modules:
            module = ModuleType(name)
            module.__path__ = []
            modules[name] = module
            monkeypatch.setitem(sys.modules, name, module)
            parent, _, child = name.rpartition(".")
            if parent:
                setattr(install(parent), child, module)
        return modules[name]

    return install


@pytest.fixture
def simulation_clock(monkeypatch):
    manager = SimpleNamespace(get_simulation_time=lambda: 1.0, get_num_physics_steps=lambda: 60,
                              get_physics_dt=lambda: 1 / 60)
    monkeypatch.setitem(sys.modules, "isaacsim.core.simulation_manager",
                        SimpleNamespace(SimulationManager=manager))
    return manager
