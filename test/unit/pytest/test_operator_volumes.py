"""Exercise the run hook with real base TOML parsing and stubbed host setup."""

import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

REPO = Path(__file__).resolve().parents[3]
REPO_VOLUMES = """\
[[volumes]]
source = "${WS_PATH}"
target = "/work"

[[volumes]]
source = "${WS_PATH}/cache dir"
target = "/cache"

[[volumes]]
source = "${WS_PATH}/logs"
target = "/logs"
"""
MODEL_VOLUME = """\
[[volumes]]
source = "./models"
target = "/models"
mode = "ro"
"""


@pytest.fixture
def run_hook(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (tmp_path / ".env.generated").write_text(
        f"WS_PATH={workspace}\nUSER_NAME=operator\n", encoding="utf-8"
    )
    (tmp_path / "setup.toml").write_text(REPO_VOLUMES, encoding="utf-8")
    (tmp_path / ".base").symlink_to(REPO / ".base", target_is_directory=True)
    script = tmp_path / "script"
    script.mkdir()
    (script / "checkout_identity.sh").write_text("exit 0\n", encoding="utf-8")
    init_dirs = script / "init_isaac_dirs.sh"
    init_dirs.write_text(
        '#!/usr/bin/env bash\nset -e\nmkdir -p "${FILE_PATH}/workspace/cache dir"\n'
        'touch "${FILE_PATH}/init-ran"\n',
        encoding="utf-8",
    )
    init_dirs.chmod(0o755)
    bridge = tmp_path / "toml-bridge"
    bridge.write_text(
        f'#!/usr/bin/env bash\nexec {shlex.join([sys.executable, str(REPO / ".base/dockerfile/toml_bridge.py")])} "$@"\n',
        encoding="utf-8",
    )
    bridge.chmod(0o755)

    def run(local=None, *, args=("-t", "headless", "-d"), expected_status=0):
        if local is not None:
            (tmp_path / "setup.local.toml").write_text(local, encoding="utf-8")
        result = subprocess.run(
            [REPO / "script/hooks/pre/run.sh", *args],
            cwd=tmp_path.parent,
            env={
                **os.environ,
                "FILE_PATH": str(tmp_path),
                "HOME": str(tmp_path),
                "ISAAC_IDENTITY_LIB": str(script / "checkout_identity.sh"),
                "PATH": f"{tmp_path}:{os.environ['PATH']}",
                "TOML_BRIDGE_FORCE_DOCKER": "0",
            },
            text=True,
            capture_output=True,
        )
        assert (tmp_path / "init-ran").is_file()
        assert result.returncode == expected_status, result.stderr
        assert result.stdout == ""
        return result.stderr

    return run


def test_lists_every_missing_mount_and_continues(run_hook, tmp_path):
    (tmp_path / "models").mkdir()
    workspace_only = REPO_VOLUMES.split("\n\n", 1)[0] + "\n\n"
    warning = run_hook(workspace_only + MODEL_VOLUME)
    assert "setup.local.toml" in warning
    assert "${WS_PATH}/cache dir:/cache" in warning
    assert "${WS_PATH}/logs:/logs" in warning
    assert "${WS_PATH}:/work" not in warning
    assert "./models:/models" not in warning


def test_changed_source_at_same_target_does_not_cover_repo_mount(run_hook, tmp_path):
    (tmp_path / "other-logs").mkdir()
    warning = run_hook(REPO_VOLUMES.replace("${WS_PATH}/logs", "./other-logs"))
    assert "${WS_PATH}/logs:/logs" in warning


def test_complete_list_with_extra_mount_and_custom_mode_is_silent(run_hook, tmp_path):
    (tmp_path / "workspace/logs").mkdir()
    (tmp_path / "models").mkdir()
    workspace, cache, logs = REPO_VOLUMES.strip().split("\n\n")
    local = "\n\n".join([workspace, logs, cache + '\nmode = "ro"', MODEL_VOLUME])
    assert run_hook(local) == ""


@pytest.mark.parametrize("local", [None, '[project]\nname = "isolated"\n'])
def test_inherited_volumes_are_silent(run_hook, local, tmp_path):
    (tmp_path / "workspace/logs").mkdir()
    assert run_hook(local) == ""


def test_explicit_empty_list_warns_for_every_repo_mount(run_hook):
    warning = run_hook("volumes = [\n]\n")
    assert "${WS_PATH}:/work" in warning
    assert "${WS_PATH}/cache dir:/cache" in warning
    assert "${WS_PATH}/logs:/logs" in warning


def test_advisory_parse_failure_warns_without_listing_unverified_mounts(run_hook):
    warning = run_hook("[[volumes]")
    assert "could not check setup.local.toml volume coverage" in warning
    assert "${WS_PATH}:/work" not in warning


def assert_missing_sources(stderr, *paths):
    lines = stderr.splitlines()
    header = "[run] ERROR: bind-mount source does not exist (docker would create it as root):"
    assert header in lines
    start = lines.index(header) + 1
    listed = lines[start : start + len(paths)]
    assert all(line.startswith((" ", "\t")) for line in listed)
    expected = {str(path) for path in paths}
    assert {line.strip() for line in listed} == expected
    hint = next(line for line in lines[start + len(paths) :] if "mkdir -p " in line)
    assert expected.issubset(shlex.split(hint.split("mkdir -p ", 1)[1]))
    assert all(not path.exists() for path in paths)


def test_missing_bind_source_aborts_after_init(run_hook, tmp_path):
    error = run_hook(expected_status=1)
    assert_missing_sources(error, tmp_path / "workspace/logs")


def test_existing_bind_sources_including_file_are_silent(run_hook, tmp_path):
    (tmp_path / "workspace/logs").touch()
    assert run_hook() == ""


def test_missing_relative_operator_source_aborts(run_hook, tmp_path):
    (tmp_path / "workspace/logs").mkdir()
    error = run_hook(REPO_VOLUMES + MODEL_VOLUME, expected_status=1)
    assert_missing_sources(error, tmp_path / "models")


@pytest.mark.parametrize(
    ("stage", "args"),
    [
        ("headless", ("-d", "-t", "headless")),
        ("devel-test", ("--lang", "en", "--target", "test")),
    ],
)
def test_missing_source_from_selected_stage_aborts(run_hook, tmp_path, stage, args):
    (tmp_path / "workspace/logs").mkdir()
    local = f'["stage:{stage}"]\n"volumes.mount_1" = "./models:/models:ro"\n'
    error = run_hook(local, args=args, expected_status=1)
    assert_missing_sources(error, tmp_path / "models")


@pytest.mark.parametrize("command", [(), ("--", "-t", "gui"), ("viewer", "--target", "gui")])
def test_ignores_sources_from_inactive_stages(run_hook, tmp_path, command):
    (tmp_path / "workspace/logs").mkdir()
    local = '["stage:gui"]\n"volumes.mount_1" = "./models:/models:ro"\n'
    assert run_hook(local, args=("-t", "headless", *command)) == ""


def test_home_relative_bind_source_expands_before_check(run_hook, tmp_path):
    (tmp_path / "workspace/logs").mkdir()
    local = REPO_VOLUMES + MODEL_VOLUME.replace("./models", "~/models")
    error = run_hook(local, expected_status=1)
    assert_missing_sources(error, tmp_path / "models")
    (tmp_path / "models").mkdir()
    assert run_hook(local) == ""


def test_bind_source_with_undefined_variable_is_ignored(run_hook, tmp_path):
    (tmp_path / "workspace/logs").mkdir()
    local = REPO_VOLUMES + MODEL_VOLUME.replace("./models", "${WS_PATH}/${MISSING_DIR}/models")
    assert run_hook(local) == ""


def test_named_volume_is_ignored(run_hook, tmp_path):
    (tmp_path / "workspace/logs").mkdir()
    local = REPO_VOLUMES + MODEL_VOLUME.replace("./models", "cache_vol")
    assert run_hook(local) == ""


def test_all_missing_bind_sources_are_listed(run_hook, tmp_path):
    error = run_hook(REPO_VOLUMES + MODEL_VOLUME, expected_status=1)
    assert_missing_sources(error, tmp_path / "workspace/logs", tmp_path / "models")


def test_unparseable_repo_toml_warns_and_continues(run_hook, tmp_path):
    (tmp_path / "setup.toml").write_text("[[volumes]", encoding="utf-8")
    assert "[run] WARN" in run_hook()
