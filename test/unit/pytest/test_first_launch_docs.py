import re
import shlex
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs
ROOT = Path(__file__).resolve().parents[3]
READMES = ["README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md"]


def launch_commands(readme):
    blocks = re.findall(r"^```bash\n(.*?)^```", readme.read_text(), re.MULTILINE | re.DOTALL)
    return [
        shlex.split(line, comments=True)
        for block in blocks
        for line in block.replace("\\\n", " ").splitlines()
        if line.startswith("just ")
    ]


@pytest.mark.parametrize("readme", READMES)
def test_localized_commands_cover_first_launch(readme):
    commands = launch_commands(ROOT / readme)
    assert commands == launch_commands(ROOT / READMES[0])
    setup = commands.index(["just", "docker", "setup", "apply"])
    for stage in ([], ["-t", "headless"], ["-t", "stream"]):
        build = commands.index(["just", "docker", "build", *stage])
        run = commands.index(["just", "docker", "run", *stage, "-d"])
        prefix = ["just", "docker", "exec", *stage]
        if not stage:
            prefix.append("bash")
        assert setup < build < run
        assert any(command[:len(prefix)] == prefix for command in commands[run + 1:])
    assert ["just", "docker", "stop"] in commands
    for command in commands:
        subprocess.run(["just", "--dry-run", *command[1:]], cwd=ROOT, check=True)
