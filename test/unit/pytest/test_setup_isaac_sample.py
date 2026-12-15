import json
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
_HELPER = _REPO_ROOT / "script/ci/readme_mount_models.sh"
_READMES = [
    "README.md",
    "doc/README.zh-TW.md",
    "doc/README.zh-CN.md",
    "doc/README.ja.md",
]
_MODEL_SOURCE = "/path/to/models"
_MODEL_TARGET = "/home/${USER_NAME}/models"


def _read_toml(path):
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _mount_pairs(config):
    return {(volume["source"], volume["target"]) for volume in config["volumes"]}


def test_sample_exists():
    assert _SAMPLE.is_file()


def test_sample_parses_as_toml():
    _read_toml(_SAMPLE)


def test_sample_repeats_every_repo_mount():
    sample_volumes = _read_toml(_SAMPLE)["volumes"]
    for volume in _read_toml(_SETUP)["volumes"]:
        assert volume in sample_volumes


def test_sample_mounts_model_directory_read_only():
    volumes = _read_toml(_SAMPLE)["volumes"]
    assert (_MODEL_SOURCE, _MODEL_TARGET, "ro") in {
        (volume["source"], volume["target"], volume.get("mode")) for volume in volumes
    }


def test_sample_only_configures_mounts():
    assert set(_read_toml(_SAMPLE)) == {"volumes"}


def _merge(local):
    result = subprocess.run(
        [
            sys.executable,
            _REPO_ROOT / ".base/dockerfile/toml_bridge.py",
            "--merge",
            _SETUP,
            local,
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    return json.loads(result.stdout)


def test_merged_layer_preserves_repo_mounts_and_environment():
    defaults = _read_toml(_SETUP)
    merged = _merge(_SAMPLE)
    assert _mount_pairs(defaults) | {(_MODEL_SOURCE, _MODEL_TARGET)} <= _mount_pairs(merged)
    assert defaults["environment"].items() <= merged["environment"].items()
    assert "MODEL_PATH=" not in "\n".join(merged["environment"].values())


def test_sample_excludes_personal_paths_email_and_urdf_references():
    sample = _SAMPLE.read_text(encoding="utf-8")
    assert not re.search(r"/home/[a-z]|/Users/|@|urdf", sample, re.IGNORECASE)


def test_public_docs_and_sample_link_only_to_allowed_repositories():
    allowed = {"isaac", "isaac_ros_io", "base", "omniverse_web_viewer"}
    repositories = re.compile(r"github\.com/ycpss91255-lab/([\w.-]+)", re.IGNORECASE)
    paths = {_REPO_ROOT / readme for readme in _READMES}
    paths.update((_REPO_ROOT / "doc").glob("*.md"))
    paths.add(_SAMPLE)
    for path in sorted(paths):
        for match in repositories.findall(path.read_text(encoding="utf-8")):
            name = match.casefold().removesuffix(".git")
            assert name in allowed, f"{path.relative_to(_REPO_ROOT)} links to {name}"


def _model_section(text):
    section, = (part for part in text.split("\n## ") if "setup.isaac_sample.toml" in part)
    return section


def _mount_commands(readme):
    section = _model_section((_REPO_ROOT / readme).read_text(encoding="utf-8"))
    blocks = re.findall(r"^```bash\n(.*?)^```", section, re.MULTILINE | re.DOTALL)
    return [shlex.split(line) for block in blocks for line in block.splitlines() if line]


@pytest.mark.parametrize("readme", _READMES)
def test_readme_documents_scene_recipe(readme):
    commands = _mount_commands(readme)
    assert commands == [
        ["cp", "setup.isaac_sample.toml", "setup.local.toml"],
        ["just", "docker", "setup", "apply"],
        ["just", "docker", "build", "-t", "headless"],
        ["just", "docker", "run", "-t", "headless", "-d"],
        ["just", "run", "scene", "/home/$USER/models/my robot.usd", "--ground",
         "--outputs", "joint_state,rgb,depth,imu,lidar_3d,lidar_2d"],
    ]


@pytest.mark.parametrize("readme", _READMES)
def test_readme_documents_model_configuration(readme):
    text = (_REPO_ROOT / readme).read_text(encoding="utf-8")
    section = _model_section(text)
    for literal in (
        f'source = "{_MODEL_SOURCE}"', "config/config.local.toml", "search_path",
        "https://github.com/ycpss91255-lab/base/issues/1669",
        "[run] WARNING: setup.local.toml is missing these mounts from setup.toml:",
    ):
        assert literal in section
    assert "volumes.mount" not in text
    assert "MODEL_PATH=" not in text


@pytest.mark.parametrize("existing", [False, True], ids=["new", "existing"])
def test_readme_mount_helper_preserves_repo_mounts(tmp_path, existing):
    shutil.copy2(_SAMPLE, tmp_path)
    local = tmp_path / "setup.local.toml"
    if existing:
        local.write_text('[project]\nname = "isolated"\n[environment]\nenv_11 = "KEEP=yes"\n', encoding="utf-8")
    subprocess.run(["bash", _HELPER, "/data/models"], cwd=tmp_path, check=True)

    if not existing:
        sample = _SAMPLE.read_text(encoding="utf-8")
        assert local.read_text(encoding="utf-8") == sample.replace(
            f'source = "{_MODEL_SOURCE}"', 'source = "/data/models"'
        )
    merged = _merge(local)
    assert _mount_pairs(_read_toml(_SETUP)) <= _mount_pairs(merged)
    assert {"source": "/data/models", "target": _MODEL_TARGET, "mode": "ro"} in merged["volumes"]
    assert all(volume["source"] != _MODEL_SOURCE for volume in merged["volumes"])
    assert "MODEL_PATH=" not in "\n".join(merged["environment"].values())
    if existing:
        assert merged["environment"]["env_11"] == "KEEP=yes"
        assert merged["project"]["name"] == "isolated"


def test_readme_mount_helper_rejects_existing_volume_table(tmp_path):
    header = "[[volumes]]"
    shutil.copy2(_SAMPLE, tmp_path)
    local = tmp_path / "setup.local.toml"
    original = f"{header}\n".encode()
    local.write_bytes(original)
    result = subprocess.run(["bash", _HELPER, "/data/models"], cwd=tmp_path, capture_output=True)
    assert result.returncode != 0
    assert header.encode() in result.stderr
    assert local.read_bytes() == original


@pytest.mark.parametrize("occurrences", [0, 2])
def test_readme_mount_helper_requires_one_model_source(tmp_path, occurrences):
    line = f'source = "{_MODEL_SOURCE}"\n'
    sample = _SAMPLE.read_text(encoding="utf-8").replace(line, line * occurrences)
    (tmp_path / _SAMPLE.name).write_text(sample, encoding="utf-8")
    result = subprocess.run(["bash", _HELPER, "/data/models"], cwd=tmp_path, capture_output=True)
    assert result.returncode != 0
    assert b"exactly one model source line" in result.stderr
    assert not (tmp_path / "setup.local.toml").exists()


def test_readme_mount_helper_rejects_ambiguous_source_in_local_file(tmp_path):
    shutil.copy2(_SAMPLE, tmp_path)
    local = tmp_path / "setup.local.toml"
    original = f'[project]\nsource = "{_MODEL_SOURCE}"\n'.encode()
    local.write_bytes(original)
    result = subprocess.run(["bash", _HELPER, "/data/models"], cwd=tmp_path, capture_output=True)
    assert result.returncode != 0
    assert b"exactly one model source line" in result.stderr
    assert local.read_bytes() == original


def test_readme_mount_helper_preserves_literal_path(tmp_path):
    shutil.copy2(_SAMPLE, tmp_path)
    model_dir = r"/data/a&b|c\rig"
    subprocess.run(["bash", _HELPER, model_dir], cwd=tmp_path, check=True)
    assert (model_dir, _MODEL_TARGET) in _mount_pairs(_read_toml(tmp_path / "setup.local.toml"))


def test_headless_readme_acceptance_uses_mount_helper():
    script = (_REPO_ROOT / "script/ci/headless_readme_acceptance.sh").read_text(encoding="utf-8")
    assert 'bash script/ci/readme_mount_models.sh "$fixture"' in script.splitlines()
    assert "setup add --local volumes.mount" not in script
    assert 'env ISAAC_CONFIG="$runtime"' in script
    assert 'search_path = ["%s"]' in script
    assert 'just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"' in script
