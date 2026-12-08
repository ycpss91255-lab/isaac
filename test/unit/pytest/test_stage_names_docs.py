"""Check Docker stage names in the driver and streaming guides (isaac#86)."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

_REPO_ROOT = Path(__file__).resolve().parents[3]
_READMES = ("README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md")


def test_driver_has_no_retired_stream_stage():
    driver = _REPO_ROOT / "framework/isaac_devkit/driver.py"
    assert "headless-stream" not in driver.read_text(encoding="utf-8")


@pytest.mark.parametrize("readme", _READMES)
def test_viewer_guide_starts_stream_then_runs_standalone_smoke(readme):
    content = (_REPO_ROOT / readme).read_text(encoding="utf-8")
    guide = content.split('<a id="stream-viewer"></a>')[-1].split("\n## ")[0]
    commands = [line.strip() for line in guide.splitlines() if line.startswith("just ")]
    start = commands.index("just docker run -t stream -d")
    stop = commands.index("just docker stop")
    assert commands.index("just docker build -t stream") < start < stop
    workloads = commands[start + 1:stop]
    assert "just docker exec -t stream /usr/local/bin/runheadless-host-config.sh" in workloads
    assert any("exec -t stream" in line and "/isaac-sim/python.sh" in line
               and "src/script/standalone_livestream_smoke.py" in line for line in workloads)
    assert "http://localhost:5173" in guide
    assert "network.public_ip" in guide
