"""Host-side contract for the physics engine selected at Kit startup."""

import importlib
import ipaddress
import itertools
import re
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_DIR = REPO_ROOT / "src/script"
sys.path.insert(0, str(REPO_ROOT / "framework"))

driver = importlib.import_module("isaac_devkit.driver")

ENGINE_SETTING = "--/exts/isaacsim.core.simulation_manager/default_engine="
NEWTON_EXTENSION = "isaacsim.physics.newton"


@pytest.fixture
def handoff(tmp_path, monkeypatch):
    path = tmp_path / "livestream-ports.env"
    monkeypatch.setenv("ISAAC_PORTS_ENV_FILE", str(path))
    monkeypatch.delenv("ISAAC_PHYSICS_ENGINE", raising=False)
    return path


def test_host_sample_leaves_stream_and_engine_at_defaults():
    example = REPO_ROOT / "config/host.yaml.example"
    config = yaml.safe_load(example.read_text(encoding="utf-8"))
    assert set(config) == {"network"}
    assert ipaddress.IPv4Address(config["network"]["public_ip"]).is_loopback


@pytest.mark.parametrize("engine", ["physx", "newton"])
def test_physics_engine_kit_args(engine):
    args = list(driver.physics_engine_kit_args(engine))
    if engine == "newton":
        index = args.index("--enable")
        assert args[index:index + 2] == ["--enable", NEWTON_EXTENSION]
        del args[index:index + 2]
    assert args == [ENGINE_SETTING + engine]


@pytest.mark.parametrize("caller, file_engine, expected", [
    (None, None, "physx"),
    (None, "newton", "newton"),
    ("newton", "physx", "newton"),
    ("physx", "newton", "physx"),
    ("", "newton", "physx"),
])
def test_resolve_physics_engine(handoff, monkeypatch, caller, file_engine, expected):
    if file_engine is not None:
        handoff.write_text(f"ISAAC_SIGNAL_PORT=49200\nISAAC_PHYSICS_ENGINE={file_engine}\n")
    if caller is not None:
        monkeypatch.setenv("ISAAC_PHYSICS_ENGINE", caller)
    assert driver.resolve_physics_engine() == expected


@pytest.mark.parametrize("source", ["helper", "caller", "handoff"])
def test_invalid_engine_lists_valid_choices(handoff, monkeypatch, source):
    if source == "caller":
        handoff.write_text("ISAAC_PHYSICS_ENGINE=physx\n")
        monkeypatch.setenv("ISAAC_PHYSICS_ENGINE", "bullet")
    elif source == "handoff":
        handoff.write_text("ISAAC_PHYSICS_ENGINE=bullet\n")
    with pytest.raises(ValueError) as error:
        if source == "helper":
            driver.physics_engine_kit_args("bullet")
        else:
            driver.resolve_physics_engine()
    assert {"physx", "newton"} <= set(re.findall(r"\w+", str(error.value)))


@pytest.mark.parametrize("engine", ["physx", "newton"])
def test_verify_active_engine_accepts_match(engine):
    driver.verify_active_physics_engine(engine, engine)


@pytest.mark.parametrize("configured, active", [("newton", "physx"), ("physx", "newton")])
def test_verify_active_engine_rejects_mismatch(configured, active):
    with pytest.raises(RuntimeError):
        driver.verify_active_physics_engine(configured, active)


@pytest.mark.parametrize("engine", [None, "physx", "newton", "bullet"])
def test_standalone_smoke_engine_at_boot(handoff, monkeypatch, engine):
    class BootReached(Exception):
        """Stop at the SimulationApp constructor, before the script needs Kit."""

    def capture_launch(config, experience=None):
        args = config.get("extra_args", [])
        assert [arg for arg in args if arg.startswith(ENGINE_SETTING)] == [
            ENGINE_SETTING + (engine or "physx")
        ]
        if engine == "newton":
            assert ("--enable", NEWTON_EXTENSION) in itertools.pairwise(args)
        else:
            assert NEWTON_EXTENSION not in args
        raise BootReached

    if engine is not None:
        handoff.write_text(f"ISAAC_PHYSICS_ENGINE={engine}\n")
    monkeypatch.setenv("ISAAC_STREAM_UI", "scene")
    monkeypatch.syspath_prepend(str(SCRIPT_DIR))
    monkeypatch.setitem(sys.modules, "isaacsim", SimpleNamespace(SimulationApp=capture_launch))
    with pytest.raises(ValueError if engine == "bullet" else BootReached) as error:
        runpy.run_path(str(SCRIPT_DIR / "standalone_livestream_smoke.py"))
    if engine == "bullet":
        assert {"physx", "newton"} <= set(re.findall(r"\w+", str(error.value)))


@pytest.mark.parametrize("configured, active", [
    ("physx", "physx"),
    ("newton", "newton"),
    ("newton", "physx"),
])
def test_standalone_smoke_verifies_active_engine(handoff, monkeypatch, configured, active):
    class SignalSetupReached(Exception):
        """Stop after startup verification, before the script installs signal handlers."""

    get_active = Mock(return_value=active)
    verify = Mock(wraps=driver.verify_active_physics_engine)

    def launch(config, experience=None):
        manager = SimpleNamespace(get_active_physics_engine=get_active)
        monkeypatch.setitem(sys.modules, "isaacsim.core.simulation_manager",
                            SimpleNamespace(SimulationManager=manager))
        return SimpleNamespace()

    handoff.write_text(f"ISAAC_PHYSICS_ENGINE={configured}\n")
    monkeypatch.setenv("ISAAC_STREAM_UI", "scene")
    monkeypatch.setattr(driver, "verify_active_physics_engine", verify)
    monkeypatch.setitem(sys.modules, "isaacsim", SimpleNamespace(SimulationApp=launch))
    monkeypatch.setitem(sys.modules, "pxr", SimpleNamespace(Gf=None, UsdGeom=None, UsdLux=None))
    omni = SimpleNamespace(usd=SimpleNamespace())
    monkeypatch.setitem(sys.modules, "omni", omni)
    monkeypatch.setitem(sys.modules, "omni.usd", omni.usd)
    monkeypatch.setattr("signal.signal", Mock(side_effect=SignalSetupReached))

    with pytest.raises(SignalSetupReached if configured == active else RuntimeError):
        runpy.run_path(str(SCRIPT_DIR / "standalone_livestream_smoke.py"))

    get_active.assert_called_once_with()
    verify.assert_called_once_with(configured, active)
