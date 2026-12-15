import ast
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.stream

REPO_ROOT = Path(__file__).resolve().parents[3]
SMOKE_SCRIPT = REPO_ROOT / "script/standalone_livestream_smoke.py"
sys.path.insert(0, str(REPO_ROOT / "framework"))


def test_smoke_script_calls_shared_stream_configuration():
    tree = ast.parse(SMOKE_SCRIPT.read_text(encoding="utf-8"))
    imports = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                imports[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                imports[alias.asname or root] = alias.name if alias.asname else root

    for call in ast.walk(tree):
        if isinstance(call, ast.Call):
            root, dot, member = ast.unparse(call.func).partition(".")
            target = imports.get(root, "") + dot + member
            if target.startswith("isaac_devkit.") and target.split(".")[-1] == "parse_livestream_simulation_app":
                return
    pytest.fail("The smoke script must call the shared stream configuration before Kit starts")


@pytest.mark.parametrize("value, hide_ui", [("scene", True), ("ui", False)])
def test_smoke_passes_picture_to_simulation_app(monkeypatch, tmp_path, value, hide_ui):
    class KitStartup(Exception):
        pass

    def capture_launch(launch_config, experience=None):
        assert launch_config["hide_ui"] is hide_ui
        raise KitStartup

    monkeypatch.setitem(sys.modules, "isaacsim", SimpleNamespace(SimulationApp=capture_launch))
    path = tmp_path / "stream.toml"
    path.write_text(f"[stream]\nui='{value}'\npublic_ip='localhost'")
    monkeypatch.setenv("ISAAC_STAGE", "stream")
    monkeypatch.setenv("ISAAC_CONFIG", str(path))
    with pytest.raises(KitStartup):
        runpy.run_path(str(SMOKE_SCRIPT))


def test_smoke_announces_browser_viewer(tmp_path, monkeypatch, stub_module, capsys, runtime_config):
    path = runtime_config(engine="newton")
    with path.open("a") as override:
        override.write("[stream]\npublic_ip='sim.example'\nserve_port=6517")
    monkeypatch.setenv("ISAAC_STAGE", "stream")
    url = "http://sim.example:6517"
    kit_args = []

    def launch(config, experience):
        kit_args.extend(config["extra_args"])

    stub_module("isaacsim").SimulationApp = launch
    stub_module("isaacsim.core.simulation_manager").SimulationManager = SimpleNamespace(
        get_active_physics_engine=lambda: "newton")
    pxr = stub_module("pxr")
    pxr.Gf = pxr.UsdGeom = pxr.UsdLux = None
    monkeypatch.setattr("signal.signal", lambda *args: None)

    class SceneStartup(Exception):
        pass

    def stop_at_scene():
        raise SceneStartup

    stub_module("omni.usd").get_context = stop_at_scene
    smoke = tmp_path / SMOKE_SCRIPT.name
    smoke.write_bytes(SMOKE_SCRIPT.read_bytes())
    with pytest.raises(SceneStartup):
        runpy.run_path(str(smoke))
    assert url in capsys.readouterr().out.split()
    assert "--/exts/omni.kit.livestream.app/primaryStream/publicIp=sim.example" in kit_args
