import os
import re
import shlex
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

_REPO_ROOT = Path(__file__).resolve().parents[3]
_READMES = ("README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md")


def test_driver_has_no_retired_stream_stage():
    driver = _REPO_ROOT / "framework/isaac_devkit/driver.py"
    assert "headless-stream" not in driver.read_text(encoding="utf-8")


@pytest.mark.parametrize("readme", _READMES)
def test_viewer_guide_launches_one_interactive_session(readme, tmp_path):
    text = (_REPO_ROOT / readme).read_text(encoding="utf-8")
    guide = text.split('<a id="stream-viewer"></a>')[1].split("\n## ")[0]
    commands = [shlex.split(line) for line in guide.splitlines() if line.startswith("just ")]
    build = commands.index(["just", "docker", "build", "-t", "stream"])
    start = commands.index(["just", "docker", "run", "-t", "stream", "-d"])
    workloads = [i for i, cmd in enumerate(commands) if cmd[:3] == ["just", "docker", "exec"]]
    launch, = workloads
    assert build < start < launch
    action, launcher = commands[launch][:-1], commands[launch][-1]
    assert action == ["just", "docker", "exec", "-t", "stream"]
    dockerfile = (_REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert f"COPY --chmod=0755 script/runheadless-host-config.sh {launcher}\n" in dockerfile

    hook = subprocess.run(
        ["bash", _REPO_ROOT / "script/hooks/post/run.sh", "-t", "stream", "-d"],
        env={**os.environ, "POST_RUN_DRYRUN": "1", "FILE_PATH": str(tmp_path),
             "HOST_YAML_LIB": str(_REPO_ROOT / "script/host_yaml.sh")},
        capture_output=True, check=True, text=True,
    )
    port = re.search(r"\bSERVE_PORT=(\d+)\b", hook.stdout)
    assert port
    assert f"http://localhost:{port[1]}" in guide
