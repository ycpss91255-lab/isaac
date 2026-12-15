import importlib
import ipaddress
import itertools
import json
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_DIR = REPO_ROOT / "script"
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
    example = REPO_ROOT / "script/host.yaml.example"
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


@pytest.mark.parametrize("source", ["environment", "handoff"])
def test_engine_ignores_legacy_source(handoff, monkeypatch, runtime_config, source):
    runtime_config(engine="newton")
    if source == "environment":
        monkeypatch.setenv("ISAAC_PHYSICS_ENGINE", "physx")
    else:
        handoff.write_text("ISAAC_PHYSICS_ENGINE=physx\n")
    assert driver.resolve_physics_engine() == "newton"


def test_invalid_engine_argument_lists_choices():
    with pytest.raises(ValueError) as error:
        driver.physics_engine_kit_args("bullet")
    assert {"physx", "newton"} <= set(re.findall(r"\w+", str(error.value)))


@pytest.mark.parametrize("engine", ["physx", "newton"])
def test_verify_active_engine_accepts_match(engine):
    driver.verify_active_physics_engine(engine, engine)


@pytest.mark.parametrize("configured, active", [("newton", "physx"), ("physx", "newton")])
def test_verify_active_engine_rejects_mismatch(configured, active):
    with pytest.raises(RuntimeError):
        driver.verify_active_physics_engine(configured, active)


@pytest.mark.parametrize("engine", ["physx", "newton"])
def test_standalone_smoke_engine_at_boot(runtime_config, monkeypatch, engine):
    class BootReached(Exception):
        pass

    def capture_launch(config, experience=None):
        args = config.get("extra_args", [])
        assert [arg for arg in args if arg.startswith(ENGINE_SETTING)] == [
            ENGINE_SETTING + engine
        ]
        if engine == "newton":
            assert ("--enable", NEWTON_EXTENSION) in itertools.pairwise(args)
        else:
            assert NEWTON_EXTENSION not in args
        raise BootReached

    runtime_config(engine=engine)
    monkeypatch.setenv("ISAAC_STREAM_UI", "scene")
    monkeypatch.syspath_prepend(str(SCRIPT_DIR))
    monkeypatch.setitem(sys.modules, "isaacsim", SimpleNamespace(SimulationApp=capture_launch))
    with pytest.raises(BootReached):
        runpy.run_path(str(SCRIPT_DIR / "standalone_livestream_smoke.py"))


def test_standalone_rejects_invalid_engine_before_boot(monkeypatch, runtime_config):
    from isaac_devkit.config import ConfigError

    runtime_config(engine="bullet")
    launch = Mock(side_effect=AssertionError("Kit started with invalid physics.engine"))
    monkeypatch.setitem(sys.modules, "isaacsim", SimpleNamespace(SimulationApp=launch))
    with pytest.raises(ConfigError, match=r"physics\.engine"):
        runpy.run_path(str(SCRIPT_DIR / "standalone_livestream_smoke.py"))
    launch.assert_not_called()


@pytest.mark.parametrize("configured, active", [
    ("physx", "physx"),
    ("newton", "newton"),
    ("newton", "physx"),
])
def test_standalone_smoke_verifies_active_engine(runtime_config, monkeypatch, configured, active):
    class SignalSetupReached(Exception):
        pass

    get_active = Mock(return_value=active)
    verify = Mock(wraps=driver.verify_active_physics_engine)

    def launch(config, experience=None):
        manager = SimpleNamespace(get_active_physics_engine=get_active)
        monkeypatch.setitem(sys.modules, "isaacsim.core.simulation_manager",
                            SimpleNamespace(SimulationManager=manager))
        return SimpleNamespace()

    runtime_config(engine=configured)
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


@pytest.mark.parametrize("engine,engine_args", [
    ("newton", [ENGINE_SETTING + "newton", "--enable", NEWTON_EXTENSION]),
    ("physx", [ENGINE_SETTING + "physx"]),
])
def test_kit_launcher_executes_configured_argv(tmp_path, engine, engine_args):
    executable = tmp_path / "kit launcher"
    executable.write_text("#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n")
    executable.chmod(0o755)
    selected = tmp_path / "chosen config.toml"
    tokens = ["--/app/name=Two words", "", "--enable", "example.ext"]
    selected.write_text(f"[physics]\nengine='{engine}'\n[kit]\nextra_args={json.dumps(tokens)}")
    result = subprocess.run(
        [sys.executable, "-m", "isaac_devkit.launch_kit", str(executable), "--built-in", "--",
         "my scene.usd",
         "--config", str(selected), "--verbose"],
        env={**os.environ, "ISAAC_CONFIG": "missing.toml", "PYTHONPATH": str(REPO_ROOT / "framework")},
        capture_output=True, text=True, check=True,
    )
    assert json.loads(result.stdout) == [
        "--built-in", *engine_args, *tokens, "my scene.usd", "--verbose",
    ]
    base = REPO_ROOT / "config/isaac/config.toml"
    assert f"[config] read: {base}, {selected}" in result.stderr.splitlines()
