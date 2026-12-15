import re
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("readme", [
    "README.md",
    "doc/README.zh-TW.md",
    "doc/README.zh-CN.md",
    "doc/README.ja.md",
])
def test_model_mount_guide_references_sample_config(readme):
    sections = (_ROOT / readme).read_text(encoding="utf-8").split("\n## ")
    assert any(
        "just run scene" in section
        and "config/isaac/config.local.toml" in section
        and "search_path" in section
        and "MODEL_PATH=" not in section
        and "setup.isaac_sample.toml" in section
        and "[[volumes]]" in section
        for section in sections
    )

    config_section, = (s for s in sections if "physics.engine" in s and "kit.extra_args" in s)
    example, = re.findall(r"^```toml\n(.*?)^```", config_section, re.MULTILINE | re.DOTALL)
    settings = tomllib.loads(example)
    assert "/home/<user>/models" in settings["models"]["search_path"]
    assert settings["physics"]["engine"] == "physx"
    assert settings["kit"]["extra_args"] == ["--/app/name=Robot Lab"]
    for source in ("config/isaac/config.toml", "config/isaac/config.local.toml", "--config", "ISAAC_CONFIG"):
        assert source in config_section

    for name in ("doc/test/commands.toml", "doc/test/COMMANDS.md"):
        assert "MODEL_PATH=" not in (_ROOT / name).read_text()
