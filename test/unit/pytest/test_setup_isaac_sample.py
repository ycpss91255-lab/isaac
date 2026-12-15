import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SETUP = _REPO_ROOT / "setup.toml"
_SAMPLE = _REPO_ROOT / "setup.isaac_sample.toml"
_READMES = [
    "README.md",
    "doc/README.zh-TW.md",
    "doc/README.zh-CN.md",
    "doc/README.ja.md",
]


def _read_toml(path):
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _mount_pairs(config):
    return {(volume["source"], volume["target"]) for volume in config["volumes"]}


def _model_mount(config):
    mount, = (volume for volume in config["volumes"] if volume.get("mode") == "ro")
    return mount


def test_sample_exists():
    assert _SAMPLE.is_file()


def test_sample_parses_as_toml():
    _read_toml(_SAMPLE)


def test_sample_repeats_every_repo_mount():
    assert _mount_pairs(_read_toml(_SETUP)) <= _mount_pairs(_read_toml(_SAMPLE))


def test_sample_mounts_models_read_only():
    mount = _model_mount(_read_toml(_SAMPLE))
    source = Path(mount["source"])
    assert source.name and (source.is_absolute() or source.parent == Path("${WS_PATH}"))
    assert Path(mount["target"]).is_absolute()


def test_sample_model_path_points_to_mount():
    sample = _read_toml(_SAMPLE)
    mount = _model_mount(sample)
    assert sample["environment"]["env_10"] == f"MODEL_PATH={mount['target']}"


def test_merged_layer_preserves_repo_mounts_and_environment():
    result = subprocess.run(
        [
            sys.executable,
            _REPO_ROOT / ".base/dockerfile/toml_bridge.py",
            "--merge",
            _SETUP,
            _SAMPLE,
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    defaults = _read_toml(_SETUP)
    merged = json.loads(result.stdout)
    assert _mount_pairs(defaults) <= _mount_pairs(merged)
    mount = _model_mount(_read_toml(_SAMPLE))
    assert mount in merged["volumes"]
    assert defaults["environment"].items() <= merged["environment"].items()
    assert merged["environment"]["env_10"] == f"MODEL_PATH={mount['target']}"


def test_sample_excludes_personal_paths_email_and_urdf_references():
    sample = _SAMPLE.read_text(encoding="utf-8")
    assert not re.search(r"/home/[a-z]|/Users/|@|urdf", sample, re.IGNORECASE)


def _mount_commands(readme):
    text = (_REPO_ROOT / readme).read_text(encoding="utf-8")
    section, = (
        part for part in text.split("\n## ")
        if "\njust docker setup add --local volumes.mount " in part
    )
    blocks = re.findall(r"^```bash\n(.*?)^```", section, re.MULTILINE | re.DOTALL)
    return [shlex.split(line) for block in blocks for line in block.splitlines() if line]


@pytest.mark.parametrize(("readme", "custom_mount"), [
    *((readme, False) for readme in _READMES),
    ("README.md", True),
])
def test_documented_setup_preserves_mounts(readme, custom_mount, tmp_path):
    shutil.copy2(_SETUP, tmp_path / "setup.toml")
    (tmp_path / ".base").symlink_to(_REPO_ROOT / ".base", target_is_directory=True)
    bridge = tmp_path / "toml-bridge"
    shutil.copyfile(_REPO_ROOT / ".base/dockerfile/toml_bridge.py", bridge)
    bridge.chmod(0o755)
    local = tmp_path / "setup.local.toml"
    local.write_text('[project]\nname = "isolated"\n', encoding="utf-8")
    existing = _read_toml(_SETUP)["volumes"]
    if custom_mount:
        with local.open("a", encoding="utf-8") as f:
            f.write('[[volumes]]\nsource = "/data"\ntarget = "/custom"\n')
        existing = _read_toml(local)["volumes"]

    for command in _mount_commands(readme):
        if command[:3] == ["just", "docker", "setup"] and command[3] in {"add", "set"}:
            subprocess.run(
                [*command, "--base-path", str(tmp_path)], cwd=_REPO_ROOT, check=True,
                env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
            )

    configured = _read_toml(local)
    assert configured["project"]["name"] == "isolated"
    assert configured.get("volumes") == [
        *existing, {"source": "/path/to/models", "target": "/models", "mode": "ro"},
    ]
    assert "MODEL_PATH=/models" in configured["environment"].values()


@pytest.mark.parametrize("readme", _READMES)
def test_readme_documents_scene_recipe(readme):
    commands = _mount_commands(readme)
    assert all(command[0] == "just" for command in commands)
    assert commands[-4:] == [
        ["just", "docker", "setup", "apply"],
        ["just", "docker", "build", "-t", "headless"],
        ["just", "docker", "run", "-t", "headless", "-d"],
        ["just", "run", "scene", "/models/my robot.usd", "--ground", "--outputs",
         "joint_state,rgb,depth,imu,lidar_3d,lidar_2d"],
    ]
