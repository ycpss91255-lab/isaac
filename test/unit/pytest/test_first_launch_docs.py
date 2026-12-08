import os
import re
import shlex
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs
ROOT = Path(__file__).resolve().parents[3]
READMES = ["README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md"]


def launch_lines(readme):
    content = (ROOT / readme).read_text(encoding="utf-8")
    blocks = re.findall(r"^```(?:bash|sh|shell)\n(.*?)^```", content, re.MULTILINE | re.DOTALL)
    return [
        line.strip() for block in blocks for line in block.replace("\\\n", " ").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


@pytest.mark.parametrize("readme", READMES)
def test_user_commands_only_require_just(readme):
    lines = launch_lines(readme)
    assert lines
    for line in lines:
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        command, *args = lexer
        assert command == "just", line
        assert not any(re.fullmatch(r"[();<>|&]+", arg) for arg in args), line
        assert "$(" not in line and "`" not in line, line


@pytest.mark.parametrize("readme", READMES)
def test_localized_commands_cover_first_launch(readme):
    lines = launch_lines(readme)
    assert lines == launch_lines(READMES[0])
    commands = [shlex.split(line) for line in lines]
    setup = commands.index(["just", "docker", "setup", "apply"])
    for stage, prefix in (
        ([], ["just", "docker", "exec", "bash"]),
        (["-t", "headless"], ["just", "run", "scene"]),
        (["-t", "stream"], ["just", "docker", "exec", "-t", "stream"]),
    ):
        build = commands.index(["just", "docker", "build", *stage])
        run = commands.index(["just", "docker", "run", *stage, "-d"])
        assert setup < build < run
        assert commands[run + 1][:len(prefix)] == prefix
    assert commands.count(["just", "docker", "stop"]) == 1
    for command in commands:
        subprocess.run(["just", "--dry-run", *command[1:]], cwd=ROOT, check=True)


def test_documented_setup_isolates_both_names(tmp_path):
    shutil.copy(ROOT / "setup.toml", tmp_path)
    (tmp_path / ".base").symlink_to(ROOT / ".base", target_is_directory=True)
    bridge = tmp_path / "toml-bridge"
    shutil.copy(ROOT / ".base/dockerfile/toml_bridge.py", bridge)
    bridge.chmod(0o755)
    for line in launch_lines(READMES[0]):
        command = shlex.split(line)
        if command == ["just", "docker", "setup", "apply"]:
            break
        if command[:3] == ["just", "docker", "setup"]:
            subprocess.run(
                [*command, "--base-path", str(tmp_path)], cwd=ROOT, check=True,
                env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
            )
    config = tomllib.loads((tmp_path / "setup.local.toml").read_text(encoding="utf-8"))
    project = config["project"]["name"]
    assert re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project)
    rule = config["image"]["rules"][0]
    assert rule == {"rule": f"string:{project}"}
    defaults = tomllib.loads((ROOT / "setup.toml").read_text(encoding="utf-8"))
    assert rule != defaults["image"]["rules"][0]
