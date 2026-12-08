import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_interactive_bash_loads_drop_ins_without_legacy_workspace_helper(tmp_path):
    config = tmp_path / "config"
    for layer in (".base/dist/config", "config"):
        shutil.copytree(REPO_ROOT / layer, config, dirs_exist_ok=True)

    shutil.copyfile(config / "shell/bashrc", tmp_path / ".bashrc")
    drop_ins = tmp_path / ".bashrc.d"
    shutil.copytree(config / "shell/bashrc.d", drop_ins)
    (drop_ins / "99-probe.sh").write_text("shell_probe=loaded\n")

    shell = subprocess.run(
        ["bash", "--noprofile", "-ic", 'echo "$shell_probe"; ! declare -F swc'],
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert "loaded" in shell.stdout.splitlines(), shell.stdout
    assert shell.returncode == 0, shell.stdout
