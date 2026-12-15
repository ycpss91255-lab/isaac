import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_ROOT = Path(__file__).resolve().parents[3]
_CI = _ROOT / "script/ci"
_SAMPLE = _ROOT / "setup.isaac_sample.toml"
_HEREDOC = re.compile(r"^(?P<command>[^\n]*<<-?\s*'(?P<tag>\w+)'[^\n]*)\n(?P<body>.*?)\n\s*(?P=tag)$", re.S | re.M)
_HOST_PYTHON = re.compile(r"^\s*(?:/usr/bin/)?python3?\s")
_TOML_MODULES = re.compile(r"\b(?:tomllib|tomli)\b")


def _write_exe(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _host_toml_readers(script):
    text = script.read_text(encoding="utf-8")
    return [
        match.group("command").strip()
        for match in _HEREDOC.finditer(text)
        if _HOST_PYTHON.match(match.group("command")) and _TOML_MODULES.search(match.group("body"))
    ]


@pytest.mark.parametrize("script", sorted(_CI.glob("*.sh")), ids=lambda path: path.name)
def test_ci_shell_never_reads_toml_with_the_host_python(script):
    assert _host_toml_readers(script) == []


@pytest.mark.parametrize("script", sorted(_CI.glob("*.py")), ids=lambda path: path.name)
def test_ci_python_run_on_the_runner_host_does_not_import_tomllib(script):
    text = script.read_text(encoding="utf-8")
    runs_on_host = any(
        _HOST_PYTHON.match(line) and script.name in line
        for shell in _CI.glob("*.sh")
        for line in shell.read_text(encoding="utf-8").splitlines()
    )
    assert not (runs_on_host and _TOML_MODULES.search(text))


def test_mount_helper_runs_without_tomllib_or_tomli_on_the_host_python(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    shutil.copy2(_SAMPLE, work)
    (work / "setup.local.toml").write_text('[environment]\nenv_1 = "A=1"\n', encoding="utf-8")
    host_python = tmp_path / "host_python_used"
    _write_exe(
        bin_dir / "python3",
        "#!/usr/bin/env bash\n"
        "if [[ ${1:-} == -c ]]; then\n"
        "  echo \"ModuleNotFoundError: No module named 'tomllib'\" >&2\n"
        "  exit 1\n"
        "fi\n"
        f"touch '{host_python}'\n"
        "exit 1\n",
    )
    docker_calls = tmp_path / "docker_calls"
    _write_exe(
        bin_dir / "docker",
        "#!/usr/bin/env bash\n"
        f"printf '%s\\n' \"$*\" >> '{docker_calls}'\n"
        'while [[ $# -gt 0 && $1 != python3 ]]; do shift; done\n'
        f"exec {sys.executable} \"${{@:2}}\"\n",
    )
    environment = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    environment.pop("ISAAC_CI_PYTHON", None)
    subprocess.run(
        ["bash", str(_CI / "readme_mount_models.sh"), "/data/models"],
        cwd=work,
        env=environment,
        check=True,
    )
    assert not host_python.exists()
    assert "python:3" in docker_calls.read_text(encoding="utf-8")
    result = (work / "setup.local.toml").read_text(encoding="utf-8")
    assert 'source = "/data/models"' in result
    assert 'env_1 = "A=1"' in result
