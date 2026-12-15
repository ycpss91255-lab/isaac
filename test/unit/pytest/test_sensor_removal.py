import importlib.util
import os
import subprocess
from pathlib import Path

import pytest
import yaml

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
    for term in ("sensors must come from usd", "model's toml", "before conversion"):
        assert term in message, message


def test_no_references_to_yaml_sensor_creation():
    pattern = "|".join(("setup_" + "sensor", "sensor_" + "prim", r"isaac_devkit[.]sensors"))
    result = subprocess.run(
        ["git", "grep", "-nIE", pattern, "--", ".", ":!.base",
         ":!doc/changelog/CHANGELOG.md", ":!doc/adr"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 1, result.stdout or result.stderr


@pytest.mark.parametrize("module", [
    "isaac_devkit." + "sensors",
    "isaac_devkit.sensor_" + "prim",
])
def test_yaml_sensor_modules_removed(module, monkeypatch):
    path = FRAMEWORK / (module.replace(".", "/") + ".py")
    monkeypatch.syspath_prepend(str(FRAMEWORK))
    assert not os.path.lexists(path), path
    assert importlib.util.find_spec(module) is None, module


def test_shipped_sensor_configs_removed():
    config_dir = ROOT / "config"
    assert config_dir.is_dir()
    for path in config_dir.rglob("*"):
        name = path.name.lower().removesuffix(".example")
        if path.is_file() and name.endswith((".yaml", ".yml")):
            config = yaml.safe_load(path.read_text(encoding="utf-8"))
            assert not (isinstance(config, dict) and "sensor" in config), path
