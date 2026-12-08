import re
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_REPO_ROOT = Path(__file__).resolve().parents[3]


def test_dockerignore_excludes_isaac_sim_cache_tree():
    lines = {
        line.strip()
        for line in (_REPO_ROOT / ".dockerignore").read_text().splitlines()
    }
    assert {"isaac-sim/", "isaac-sim", "/isaac-sim/"} & lines


def test_setup_toml_deploy_uses_gpu_runtime_key():
    conf = tomllib.loads((_REPO_ROOT / "setup.toml").read_text(encoding="utf-8"))
    deploy = conf["deploy"]
    assert "runtime" not in deploy
    assert "gpu_runtime" in deploy


def test_dockerfile_precreates_kit_extension_folders():
    dockerfile = (_REPO_ROOT / "Dockerfile").read_text()
    mkdirs = re.findall(r"^RUN\s+mkdir\s+-p\s+([^\n&]+)", dockerfile, re.M)
    created = {path for line in mkdirs for path in line.split()}
    assert "/isaac-sim/extsUser" in created
