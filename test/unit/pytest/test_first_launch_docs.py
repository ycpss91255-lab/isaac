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
    for stage in ([], ["-t", "headless"], ["-t", "stream"]):
        build = commands.index(["just", "docker", "build", *stage])
        run = commands.index(["just", "docker", "run", *stage, "-d"])
        prefix = ["just", "run", "scene"] if stage == ["-t", "headless"] else [
            "just", "docker", "exec", *stage,
        ]
        assert setup < build < run
        assert any(command[:len(prefix)] == prefix for command in commands[run + 1:])
    assert commands.count(["just", "docker", "stop"]) == 1
    for command in commands:
        subprocess.run(["just", "--dry-run", *command[1:]], cwd=ROOT, check=True)
