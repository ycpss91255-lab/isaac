import hashlib
import json
import os
import re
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


def test_setup_slug_persists_checkout_identity(checkout, monkeypatch, native_toml_bridge):
    monkeypatch.delenv("FILE_PATH", raising=False)
    shutil.copy(ROOT / "script/checkout_identity.sh", checkout / "script")
    recipe = (checkout / "script/local/setup/justfile.setup").read_text(encoding="utf-8")
    assert "./script/checkout_identity.sh slug" in recipe
    assert "sha256sum" not in recipe
    docker_lib = Path(".base/dist/script/docker")
    shutil.copytree(ROOT / docker_lib, checkout / docker_lib, symlinks=True)
    (checkout / "script/docker").mkdir()
    shutil.copy(ROOT / "script/docker/justfile.docker", checkout / "script/docker")
    (checkout / "script/setup.sh").symlink_to(os.readlink(ROOT / "script/setup.sh"))
    shutil.copy(ROOT / "setup.toml", checkout)
    local = checkout / "setup.local.toml"
    digest = hashlib.sha256(f"{checkout.resolve()}\n".encode()).hexdigest()
    slug = f"isaac-{digest[:12]}"
    for command in (["just", "setup", "slug"], ["./script/checkout_identity.sh", "isolate"]):
        local.write_text('[network]\nmode = "host"\n', encoding="utf-8")
        for _ in range(2):
            subprocess.run(command, cwd=checkout, check=True)
            settings = local.read_text(encoding="utf-8")
            assert not re.search(r"^#.*Per-checkout", settings, re.MULTILINE)
            config = tomllib.loads(settings)
            assert config["image"]["rules"][0] == {"rule": f"string:{slug}"}
            assert config["project"]["name"] == slug
            assert config["network"]["mode"] == "host"


def test_run_stream_targets_generated_project_then_launches_kit(checkout):
    (checkout / ".env.generated").write_text(
        "IMAGE_NAME=other-image\nPROJECT_NAME=custom-project\n", encoding="utf-8",
    )
    shutil.copytree(ROOT / "framework", checkout / "framework")
    shutil.copytree(ROOT / "config", checkout / "config", ignore=shutil.ignore_patterns("config.local.toml"))
    (checkout / "config/config.local.toml").write_text('[stream]\npublic_ip="lab.example"')
    for verb in ("run", "exec"):
        wrapper = checkout / "script" / f"{verb}.sh"
        wrapper.write_text(
            '#!/bin/sh\nprintf "%s\\n" "${0##*/}" "$@" >> calls\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
    subprocess.run(["just", "run", "stream"], cwd=checkout, check=True)
    calls = (checkout / "calls").read_text(encoding="utf-8").splitlines()
    assert calls[:-1] == ["run.sh", "-t", "stream", "-d", "exec.sh", "-t", "stream",
                         "python3", "-m", "isaac_devkit.launch_kit", "--resolved-stream"]
    assert json.loads(calls[-1])["stream_public_ip"] == "lab.example"
