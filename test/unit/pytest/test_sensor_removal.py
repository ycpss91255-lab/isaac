"""Hosted contract for USD-owned sensors (#612)."""

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
FRAMEWORK = ROOT / "framework"


def test_scene_rejects_sensor_yaml_with_usd_migration_message(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(FRAMEWORK))
    from isaac_devkit.scene import load_scene

    scene = tmp_path / "scene.yaml"
    scene.write_text(
        "robot:\n"
        "  model: robot.usda\n"
        "  pose: {xyz: [0, 0, 0], rpy: [0, 0, 0]}\n"
        "sensors: [config/imu/default.yaml]\n"
    )
    with pytest.raises(ValueError) as exc:
        load_scene(scene, tmp_path)
    message = str(exc.value).lower()
    for term in ("sensor", "usd", "sim_asset", "toml", "asset_converter"):
        assert term in message, message


def test_no_references_to_yaml_sensor_creation():
    # Spell the patterns so git grep can include this test in the search.
    pattern = "|".join(("setup_" + "sensor", "sensor_" + "prim", r"isaac_devkit[.]sensors"))
    result = subprocess.run(
        ["git", "grep", "-nIE", pattern, "--", ".", ":!.base",
         ":!doc/changelog/CHANGELOG.md", ":!src/doc/adr", ":!doc/adr"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 1, result.stdout or result.stderr


@pytest.mark.parametrize(("directory", "module"), [
    ("framework", "isaac_devkit." + "sensors"),
    ("framework", "isaac_devkit.sensor_" + "prim"),
    ("src/script", "camera_setup"),
    ("src/script", "sensor_setup"),
])
def test_yaml_sensor_modules_removed(directory, module, monkeypatch):
    root = ROOT / directory
    path = root / (module.replace(".", "/") + ".py")
    monkeypatch.syspath_prepend(str(root))
    assert not os.path.lexists(path), path
    assert importlib.util.find_spec(module) is None, module


@pytest.mark.parametrize("kind", ["camera", "imu", "lidar"])
def test_shipped_sensor_configs_removed(kind):
    configs = ROOT / "src/config" / kind
    assert not [p for p in configs.rglob("*") if p.suffix.lower() in {".yaml", ".yml"}]
