import hashlib
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.core
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "isaac checkout"
    shutil.copytree(ROOT / "script/local", root / "script/local")
    shutil.copy(ROOT / "justfile", root)
    return root


def test_setup_slug_persists_checkout_identity(checkout):
    docker_lib = Path(".base/dist/script/docker")
    shutil.copytree(ROOT / docker_lib, checkout / docker_lib, symlinks=True)
    (checkout / "script/docker").mkdir()
    shutil.copy(ROOT / "script/docker/justfile.docker", checkout / "script/docker")
    (checkout / "script/setup.sh").symlink_to(os.readlink(ROOT / "script/setup.sh"))
    shutil.copy(ROOT / "setup.toml", checkout)
    bridge = checkout / "toml-bridge"
    shutil.copy(ROOT / ".base/dockerfile/toml_bridge.py", bridge)
    bridge.chmod(0o755)
    local = checkout / "setup.local.toml"
    local.write_text('[network]\nmode = "host"\n', encoding="utf-8")
    digest = hashlib.sha256(f"{checkout.resolve()}\n".encode()).hexdigest()
    slug = f"isaac-{digest[:12]}"
    for _ in range(2):
        subprocess.run(
            ["just", "setup", "slug"], cwd=checkout, check=True,
            env={**os.environ, "PATH": f"{checkout}:{os.environ['PATH']}"},
        )
        config = tomllib.loads(local.read_text(encoding="utf-8"))
        assert config["image"]["rules"][0] == {"rule": f"string:{slug}"}
        assert config["project"]["name"] == slug
        assert config["network"]["mode"] == "host"
