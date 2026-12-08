"""Host tests for the streamed picture selection and smoke script startup."""

import ast
import re
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.stream

REPO_ROOT = Path(__file__).resolve().parents[3]
SMOKE_SCRIPT = REPO_ROOT / "src/script/standalone_livestream_smoke.py"
sys.path.insert(0, str(REPO_ROOT / "framework"))

from isaac_devkit import driver  # noqa: E402


@pytest.fixture
def ports_file(tmp_path, monkeypatch):
    path = tmp_path / "livestream-ports.env"
    monkeypatch.setenv("ISAAC_PORTS_ENV_FILE", str(path))
    monkeypatch.delenv("ISAAC_STREAM_UI", raising=False)
    return path


@pytest.mark.parametrize("value, hide_ui", [
    (None, True), ("", True), ("scene", True), ("ui", False),
])
def test_stream_picture_from_environment(ports_file, monkeypatch, value, hide_ui):
    if value is not None:
        monkeypatch.setenv("ISAAC_STREAM_UI", value)
    assert driver.resolve_stream_hide_ui() is hide_ui


@pytest.mark.parametrize("line, hide_ui", [
    ("", True),
    ("ISAAC_STREAM_UI=", True),
    ("ISAAC_STREAM_UI=scene", True),
    ("ISAAC_STREAM_UI=ui", False),
])
def test_stream_picture_from_handoff_file(ports_file, line, hide_ui):
    ports_file.write_text(f"ISAAC_SIGNAL_PORT=49200\n{line}\n", encoding="utf-8")
    assert driver.resolve_stream_hide_ui() is hide_ui


@pytest.mark.parametrize("value", ["scene", ""])
def test_caller_overrides_ui_in_file(ports_file, monkeypatch, value):
    ports_file.write_text("ISAAC_STREAM_UI=ui\n", encoding="utf-8")
    monkeypatch.setenv("ISAAC_STREAM_UI", value)
    assert driver.resolve_stream_hide_ui() is True


@pytest.mark.parametrize("source", ["caller", "file"])
def test_invalid_stream_picture_lists_modes(ports_file, monkeypatch, source):
    if source == "caller":
        ports_file.write_text("ISAAC_STREAM_UI=scene\n", encoding="utf-8")
        monkeypatch.setenv("ISAAC_STREAM_UI", "panels")
    else:
        ports_file.write_text("ISAAC_STREAM_UI=panels\n", encoding="utf-8")
    with pytest.raises(ValueError) as error:
        driver.resolve_stream_hide_ui()
    assert {"scene", "ui"} <= set(re.findall(r"\w+", str(error.value)))


def test_smoke_script_calls_shared_stream_configuration():
    tree = ast.parse(SMOKE_SCRIPT.read_text(encoding="utf-8"))
    # The smoke script may use the resolver directly or the driver's launch config.
    helpers = {"resolve_stream_hide_ui", "parse_livestream_simulation_app"}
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
            if target.startswith("isaac_devkit.") and target.split(".")[-1] in helpers:
                return
    pytest.fail("The smoke script must call the shared stream configuration before Kit starts")


@pytest.mark.parametrize("value, hide_ui", [("scene", True), ("ui", False)])
def test_smoke_passes_picture_to_simulation_app(monkeypatch, value, hide_ui):
    class KitStartup(Exception):
        """Stop the smoke script at the Kit boundary."""

    def capture_launch(launch_config, experience=None):
        assert launch_config["hide_ui"] is hide_ui
        raise KitStartup

    monkeypatch.setitem(sys.modules, "isaacsim", SimpleNamespace(SimulationApp=capture_launch))
    monkeypatch.setenv("ISAAC_STREAM_UI", value)
    with pytest.raises(KitStartup):
        runpy.run_path(str(SMOKE_SCRIPT))


@pytest.mark.parametrize("host_yaml, url", [
    ("", "http://localhost:5173"),
    ("network:\n  public_ip: sim.example\nlivestream:\n  ports:\n    serve: 6517\n",
     "http://sim.example:6517"),
])
def test_smoke_announces_browser_viewer(tmp_path, monkeypatch, stub_module, capsys, host_yaml, url):
    config_file = tmp_path / "host.yaml"
    if host_yaml:
        config_file.write_text(host_yaml, encoding="utf-8")
    monkeypatch.setenv("HOST_YAML_FILE", str(config_file))
    monkeypatch.setenv("HOST_YAML_LIB", str(REPO_ROOT / "script/host_yaml.sh"))
    monkeypatch.delenv("PUBLIC_IP", raising=False)
    kit_args = []

    def launch(config, experience):
        kit_args.extend(config["extra_args"])

    stub_module("isaacsim").SimulationApp = launch
    stub_module("isaacsim.core.simulation_manager").SimulationManager = SimpleNamespace(
        get_active_physics_engine=lambda: "physx")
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
    if host_yaml:
        assert "--/exts/omni.kit.livestream.app/primaryStream/publicIp=sim.example" in kit_args
