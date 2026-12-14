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
def configured_checkout(tmp_path, monkeypatch, native_toml_bridge):
    repo = Path(__file__).resolve().parents[3]
    root = tmp_path / "checkout"
    root.mkdir()
    shutil.copytree(repo / "script", root / "script", symlinks=True)
    (root / ".base").symlink_to(repo / ".base")
    for name in ("Dockerfile", "justfile", "setup.toml"):
        shutil.copy(repo / name, root / name, follow_symlinks=False)

    # The preview prints a Compose command without reading its service graph.
    # Seed only the state needed to operate on this temporary checkout.
    (root / "compose.yaml").write_text("services: {}\n")
    (root / ".env.generated").write_text(
        f"IMAGE_NAME=isaac\nPROJECT_NAME=local-isaac\nWS_PATH={root}\n"
    )
    monkeypatch.setenv("HOME", str(tmp_path))
    return root


@pytest.fixture
def setup_checkout(configured_checkout):
    # setup and init locate the checkout from the physical path of their
    # vendored scripts. Give them a private tree before they write anything.
    root = configured_checkout
    subtree = root / ".base"
    source = subtree.resolve()
    subtree.unlink()
    shutil.copytree(source, subtree, symlinks=True)
    return root


@pytest.fixture
def docker_calls(native_toml_bridge, tmp_path):
    """Record Docker argv without replacing just, a recipe, a wrapper or a hook."""
    log = tmp_path / "calls.jsonl"
    docker = native_toml_bridge / "docker"
    docker.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"with open({str(log)!r}, 'a') as calls:\n"
        "    print(json.dumps(sys.argv[1:]), file=calls)\n"
    )
    docker.chmod(0o755)
    return log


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


@pytest.fixture
def load_ci_script(monkeypatch):
    ci = Path(__file__).resolve().parents[3] / "script/ci"
    monkeypatch.syspath_prepend(str(ci))

    def load(relative_path):
        path = ci / relative_path
        spec = importlib.util.spec_from_file_location(path.stem, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    return load
