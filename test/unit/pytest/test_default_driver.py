import subprocess
import sys
import types
from pathlib import Path

import pytest

FRAMEWORK = Path(__file__).resolve().parents[3] / "framework"
sys.path.insert(0, str(FRAMEWORK))

from isaac_devkit.default_driver import DefaultSceneDriver  # noqa: E402
from isaac_devkit import driver as id_mod  # noqa: E402

pytestmark = pytest.mark.core


def test_is_an_isaac_driver():
    assert issubclass(DefaultSceneDriver, id_mod.IsaacDriver)


def test_requires_a_usd_path():
    with pytest.raises(ValueError):
        DefaultSceneDriver("")


def test_relative_usd_becomes_absolute(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    usd = Path("robot.usda")
    usd.touch()
    assert DefaultSceneDriver(usd_path=usd).USD == str(tmp_path / usd)


@pytest.mark.parametrize("url", [
    "https://assets.example.org/scenes/robot.usd",
    "omniverse://localhost/Projects/robot.usd",
], ids=["https", "omniverse"])
def test_remote_usd_kept_verbatim(url):
    assert DefaultSceneDriver(url).USD == url


def test_package_uri_resolves_under_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    driver = DefaultSceneDriver("package://robot/models/scene.usd")
    assert driver.USD == str(tmp_path / "package:/robot/models/scene.usd")


def test_inherits_stage_open_and_lifecycle_hooks():
    for name in ("_open_stage", "setup", "main", "shutdown"):
        assert getattr(DefaultSceneDriver, name) is getattr(id_mod.IsaacDriver, name)


def test_run_opens_usd_plays_ticks_and_closes(tmp_path, monkeypatch):
    calls = []
    usd = tmp_path / "robot.usda"
    usd.touch()
    stage = types.SimpleNamespace(Traverse=lambda: ())

    class SimulationApp:
        def __init__(self, launch_config, experience=None):
            self.ticks = 0
            calls.append("boot")

        def is_running(self):
            return self.ticks < 3

        def update(self):
            self.ticks += 1
            calls.append("update")

        def close(self, *, exit_code):
            calls.append(("close", exit_code))

    def open_stage(path):
        calls.append(("open", path))
        return True, stage

    package = types.ModuleType("isaacsim")
    package.SimulationApp = SimulationApp
    monkeypatch.setitem(sys.modules, package.__name__, package)
    for name in ("core", "experimental", "utils", "stage"):
        package.__path__ = []
        child = types.ModuleType(f"{package.__name__}.{name}")
        setattr(package, name, child)
        monkeypatch.setitem(sys.modules, child.__name__, child)
        package = child
    package.open_stage = open_stage
    package.is_stage_loading = lambda: False

    omni = types.ModuleType("omni")
    omni.__path__ = []
    omni.usd = types.ModuleType("omni.usd")
    omni.usd.StageState = types.SimpleNamespace(OPENED="opened")
    context = types.SimpleNamespace(get_stage_state=lambda: omni.usd.StageState.OPENED)
    omni.usd.get_context = lambda: context
    monkeypatch.setitem(sys.modules, "omni", omni)
    monkeypatch.setitem(sys.modules, "omni.usd", omni.usd)

    manager = types.SimpleNamespace(
        SimulationManager=types.SimpleNamespace(get_active_physics_engine=lambda: "physx"),
    )
    monkeypatch.setitem(sys.modules, "isaacsim.core.simulation_manager", manager)
    monkeypatch.setattr(id_mod.signal, "signal", lambda *_: None)
    monkeypatch.delenv("ISAAC_LIVESTREAM", raising=False)
    monkeypatch.delenv("ISAAC_IO_PLUGIN", raising=False)
    monkeypatch.delenv("ISAAC_PHYSICS_ENGINE", raising=False)
    monkeypatch.setenv("ISAAC_PORTS_ENV_FILE", str(tmp_path / "absent.env"))
    driver = DefaultSceneDriver(usd)
    monkeypatch.setattr(driver, "_ensure_scene_defaults",
                        lambda stage: calls.append(("defaults", stage)))
    monkeypatch.setattr(driver, "_align_timeline", lambda stage: calls.append(("align", stage)))
    monkeypatch.setattr(driver, "_play_timeline", lambda: calls.append("play"))

    driver.run()
    assert calls == [
        "boot", ("open", str(usd)), ("defaults", stage), ("align", stage), "play",
        "update", "update", "update", ("close", 0),
    ]


@pytest.mark.parametrize("module", ["default_driver", "run_scene"])
def test_import_is_kit_free(module):
    probe = """
import importlib
import sys
sys.path.insert(0, sys.argv[1])
importlib.import_module("isaac_devkit." + sys.argv[2])
leaked = [m for m in sys.modules if m.partition(".")[0] in {"omni", "pxr", "isaacsim"}]
assert not leaked, leaked
"""
    result = subprocess.run(
        [sys.executable, "-c", probe, str(FRAMEWORK), module],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
