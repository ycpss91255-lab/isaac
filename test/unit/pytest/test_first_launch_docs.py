import re
import shlex
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs
ROOT = Path(__file__).resolve().parents[3]
READMES = ["README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md"]


def launch_lines(readme):
    content = (ROOT / readme).read_text(encoding="utf-8")
    blocks = re.findall(r"^```(?:bash|sh|shell)\n(.*?)^```", content, re.MULTILINE | re.DOTALL)
    lines = [
        line.strip() for block in blocks for line in block.replace("\\\n", " ").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert lines[0] == (
        "curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh "
        '| bash -s -- --to "$HOME/.local/bin" --tag "$(./.base/dist/script/base/just-version.sh)"'
    )
    return lines[1:]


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
    ):
        build = commands.index(["just", "docker", "build", *stage])
        run = commands.index(["just", "docker", "run", *stage, "-d"])
        assert setup < build < run
        assert commands[run + 1][:len(prefix)] == prefix
    stream_build = commands.index(["just", "docker", "build", "-t", "stream"])
    assert setup < stream_build
    assert commands[stream_build + 1] == ["just", "run", "stream"]
    assert commands.count(["just", "docker", "stop"]) == 1
    for command in commands:
        subprocess.run(["just", "--dry-run", *command[1:]], cwd=ROOT, check=True)


def test_first_launch_configures_checkout_before_apply():
    assert launch_lines(READMES[0])[:2] == ["just setup slug", "just docker setup apply"]
