import os
import shutil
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
    build, launch = [
        shlex.split(line) for line in guide.splitlines() if line.lstrip().startswith("just ")
    ]
    assert build == ["just", "docker", "build", "-t", "stream"]
    assert launch == ["just", "run", "stream"]

    shutil.copytree(_REPO_ROOT / "config", tmp_path / "config", ignore=shutil.ignore_patterns("config.local.toml"))
    (tmp_path / "config/config.local.toml").write_text('[stream]\npublic_ip="example.org"')
    shutil.copytree(_REPO_ROOT / "framework", tmp_path / "framework")
    shutil.copytree(_REPO_ROOT / "script/local", tmp_path / "script/local")
    shutil.copy(_REPO_ROOT / "script/owv_image.sh", tmp_path / "script/owv_image.sh")
    hook = subprocess.run(
        ["bash", _REPO_ROOT / "script/hooks/post/run.sh", "-t", "stream", "-d"],
        env={
            "PATH": os.environ["PATH"],
            "POST_RUN_DRYRUN": "1",
            "FILE_PATH": str(tmp_path),
        },
        capture_output=True, check=True, text=True,
    )
    port = re.search(r"\bSERVE_PORT=(\d+)\b", hook.stdout)
    assert port
    assert port[1] in guide
    assert "https://github.com/ycpss91255-lab/omniverse_web_viewer" in guide
