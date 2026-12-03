"""Load the shared group guard (isaac#434): see test/group_markers.py."""

import importlib.util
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
def stub_module(monkeypatch):
    """Install a temporary module and its parents for hosted Isaac imports."""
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
    """A 60 Hz readout clock for hosted sensor readers."""
    manager = SimpleNamespace(get_simulation_time=lambda: 1.0, get_num_physics_steps=lambda: 60,
                              get_physics_dt=lambda: 1 / 60)
    monkeypatch.setitem(sys.modules, "isaacsim.core.simulation_manager",
                        SimpleNamespace(SimulationManager=manager))
    return manager
