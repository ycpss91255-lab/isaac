import re
import subprocess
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


def test_runtime_defaults():
    path = _REPO_ROOT / "config/config.toml"
    assert tomllib.loads(path.read_text()) == {
        "stream": {"public_ip": "auto", "serve_port": 5173, "signal_port": 49100,
                   "media_port": 47998, "ui": "ui", "startup_timeout_s": 60},
        "physics": {"engine": "newton"},
        "models": {"search_path": ["models"]},
        "io": {"plugin": ""},
        "kit": {"extra_args": []},
    }


def test_runtime_config_header_points_to_local_overrides():
    text = (_REPO_ROOT / "config/config.toml").read_text()
    header = text.lstrip().split("[", 1)[0]
    assert any("config/config.local.toml" in line for line in header.splitlines() if line.startswith("#"))


@pytest.mark.parametrize("ignore_file", [".gitignore", ".dockerignore"])
def test_local_runtime_configs_are_ignored(ignore_file, tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_bytes((_REPO_ROOT / ignore_file).read_bytes())
    ignored = ["config/config.local.toml", "config/config.lab.toml", "config/lab.local.toml"]
    kept = ["config/config.toml", "config/other/config.local.toml"]
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", *ignored, *kept],
        cwd=tmp_path, capture_output=True, text=True, check=True,
    )
    assert result.stdout.splitlines() == ignored


def test_runtime_defaults_are_tracked():
    subprocess.run(["git", "ls-files", "--error-unmatch", "config/config.toml"],
                   cwd=_REPO_ROOT, check=True)


def test_kit_extra_args_is_marked_advanced():
    text = (_REPO_ROOT / "config/config.toml").read_text()
    comment = text.split("[kit]", 1)[1].split("extra_args", 1)[0]
    assert "Advanced: additional Kit arguments, one token per string." in comment
    for name in ("README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md"):
        row = next(line for line in (_REPO_ROOT / name).read_text().splitlines()
                   if line.startswith("| `kit.extra_args`"))
        assert any(word in row for word in ("Advanced", "進階", "进阶", "上級")), name


def test_runtime_config_lists_stream_settings_first():
    text = (_REPO_ROOT / "config/config.toml").read_text()
    assert "just stream check" in text.split("[stream]")[0]
    defaults = tomllib.loads(text)
    assert list(defaults) == ["stream", "physics", "models", "io", "kit"]
    assert list(defaults["stream"]) == [
        "public_ip", "serve_port", "signal_port", "media_port", "ui", "startup_timeout_s",
    ]
