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
    build, start, launch = [
        shlex.split(line) for line in guide.splitlines() if line.lstrip().startswith("just ")
    ]
    assert build == ["just", "docker", "build", "-t", "stream"]
    assert start == ["just", "docker", "run", "-t", "stream", "-d"]
    dockerfile = (_REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    launcher = re.search(r"^COPY (?:--\S+ )*script/runheadless-host-config.sh (\S+)$",
                         dockerfile, re.MULTILINE)
    assert launcher
    assert launch == ["just", "docker", "exec", "-t", "stream", launcher[1]]

    hook = subprocess.run(
        ["bash", _REPO_ROOT / "script/hooks/post/run.sh", "-t", "stream", "-d"],
        env={
            "PATH": os.environ["PATH"],
            "POST_RUN_DRYRUN": "1",
            "FILE_PATH": str(tmp_path),
            "HOST_YAML_LIB": str(_REPO_ROOT / "script/host_yaml.sh"),
        },
        capture_output=True, check=True, text=True,
    )
    port = re.search(r"\bSERVE_PORT=(\d+)\b", hook.stdout)
    assert port
    assert f"http://localhost:{port[1]}" in guide
