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


def test_setup_defaults_accept_eula_without_telemetry_consent():
    conf = tomllib.loads((_REPO_ROOT / "setup.toml").read_text(encoding="utf-8"))
    env = dict(entry.split("=", 1) for entry in conf["environment"].values())
    assert env["ACCEPT_EULA"] == "Y"
    assert env.keys().isdisjoint({"PRIVACY_CONSENT", "OMNI_ENV_PRIVACY_CONSENT"})


def test_pythonpath_entries_exist_in_workspace_mount():
    conf = tomllib.loads((_REPO_ROOT / "setup.toml").read_text(encoding="utf-8"))
    workspace, = (v["target"] for v in conf["volumes"] if v["source"] == "${WS_PATH}")
    pythonpath, = (
        value.removeprefix("PYTHONPATH=")
        for value in conf["environment"].values()
        if value.startswith("PYTHONPATH=")
    )
    for entry in pythonpath.split(":"):
        relative = Path(entry).relative_to(workspace)
        assert (_REPO_ROOT / relative).is_dir(), entry


def test_dockerfile_precreates_kit_extension_folders():
    dockerfile = (_REPO_ROOT / "Dockerfile").read_text()
    mkdirs = re.findall(r"^RUN\s+mkdir\s+-p\s+([^\n&]+)", dockerfile, re.M)
    created = {path for line in mkdirs for path in line.split()}
    assert "/isaac-sim/extsUser" in created


def test_dockerfile_does_not_expose_ssh():
    dockerfile = (_REPO_ROOT / "Dockerfile").read_text().replace("\\\n", " ")
    for ports in re.findall(r"^[ \t]*EXPOSE[ \t]+(.+)$", dockerfile, re.I | re.M):
        assert {"22", "22/tcp"}.isdisjoint(ports.lower().split()), ports
