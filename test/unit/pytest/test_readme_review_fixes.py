import re
import shutil
from pathlib import Path

import pytest

from isaac_devkit.config import load_config

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
READMES = ["README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md"]
EXPORT_PATH = 'export PATH="$HOME/.local/bin:$PATH"'


def _text(readme):
    return (ROOT / readme).read_text(encoding="utf-8")


def _paragraphs(readme):
    return _text(readme).split("\n\n")


@pytest.mark.parametrize("readme", READMES)
def test_just_install_is_followed_by_a_path_export_before_first_just_command(readme):
    text = _text(readme)
    wget = text.index("wget --https-only")
    assert wget < text.index(EXPORT_PATH) < text.index("just setup slug")


@pytest.mark.parametrize("readme", READMES)
def test_force_explanation_names_the_destination_file_not_the_version(readme):
    paragraph, = (p for p in _paragraphs(readme) if "`--force`" in p and "`already exists`" in p)
    assert "~/.local/bin/just" in paragraph


@pytest.mark.parametrize("readme", READMES)
def test_host_python_minimum_is_3_10_and_tomli_is_not_requested(readme):
    text = _text(readme)
    prerequisites = next(p for p in _paragraphs(readme) if "NVIDIA Container Toolkit" in p)
    assert "Python 3.10" in prerequisites
    assert "tomli" not in text
    assert "3.11" not in text


@pytest.mark.parametrize("readme", READMES)
def test_full_toml_example_passes_validation_when_copied(readme, tmp_path):
    blocks = re.findall(r"^```toml\n(.*?)^```", _text(readme), re.MULTILINE | re.DOTALL)
    chapter, = ([block] for block in blocks if "[physics]" in block)
    (tmp_path / "config").mkdir()
    shutil.copy(ROOT / "config/config.toml", tmp_path / "config/config.toml")
    (tmp_path / "config/config.local.toml").write_text(chapter[0], encoding="utf-8")
    (tmp_path / "models").mkdir()
    settings = load_config(argv=[], environ={}, repo_root=tmp_path)
    assert settings.physics_engine == "newton"


@pytest.mark.parametrize("readme", READMES)
def test_ros2_plugin_uses_the_real_entry_point_and_names_the_launch_path(readme):
    text = _text(readme)
    assert 'plugin = "isaac_ros_io:attach"' in text
    assert 'plugin = "module:function"' not in text
    row = next(line for line in text.splitlines() if line.startswith("| `io.plugin`"))
    assert "`just run scene`" in row
    ros2 = text.split("\n## ROS 2\n", 1)[1].split("\n## ", 1)[0]
    assert "`just run stream`" in ros2 and "`just run scene`" in ros2
    assert "isaacsim.ros2.bridge" in ros2


@pytest.mark.parametrize("readme", READMES)
def test_stream_check_documents_the_missing_default_route_exit(readme):
    paragraph, = (p for p in _paragraphs(readme) if "`just stream check`" in p and "5174" in p)
    assert 'public_ip = "auto"' in paragraph


@pytest.mark.parametrize("readme", READMES)
def test_gui_auto_detection_mentions_wayland_and_the_forced_gui_stage(readme):
    paragraph, = (p for p in _paragraphs(readme) if "`GUI=false`" in p)
    assert "`WAYLAND_DISPLAY`" in paragraph
    assert '`gui.mode = "force"`' in paragraph


@pytest.mark.parametrize("readme", READMES)
def test_gui_condition_is_the_verified_x11_display_not_wayland_alone(readme):
    paragraph, = (p for p in _paragraphs(readme) if "`GUI=false`" in p)
    assert "X11" in paragraph and "XWayland" in paragraph
    assert "`DISPLAY` or `WAYLAND_DISPLAY`" not in paragraph
    assert "`DISPLAY` または `WAYLAND_DISPLAY`" not in paragraph
    assert not any(f"`DISPLAY` {conj} `WAYLAND_DISPLAY`" in paragraph for conj in ("或", "或者"))


@pytest.mark.parametrize("readme", READMES)
def test_hardware_lists_the_official_minimum_spec_column(readme):
    prerequisites = next(p for p in _paragraphs(readme) if "NVIDIA Container Toolkit" in p)
    for term in ("Ubuntu 22.04", "24.04", "Ryzen 5", "32 GB", "50 GB SSD", "RTX 4080", "16 GB", "595.58.03", "6.2.0"):
        assert term in prerequisites, f"{readme} hardware paragraph lacks {term}"
    assert "docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html" in prerequisites
