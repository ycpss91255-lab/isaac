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
        and "config/config.local.toml" in section
        and "search_path" in section
        and "MODEL_PATH=" not in section
        and "setup.isaac_sample.toml" in section
        and "[[volumes]]" in section
        for section in sections
    )

    config_section, = (s for s in sections if "physics.engine" in s and "kit.extra_args" in s)
    example, = re.findall(r"^```toml\n(.*?)^```", config_section, re.MULTILINE | re.DOTALL)
    settings = tomllib.loads(example)
    assert "/home/<user>/models" in config_section
    assert settings["models"]["search_path"] == ["models"]
    assert settings["physics"]["engine"] == "newton"
    assert settings["io"]["plugin"] == ""
    assert settings["kit"]["extra_args"] == ["--/app/name=Robot Lab"]
    for source in ("config/config.toml", "config/config.local.toml", "--config", "ISAAC_CONFIG"):
        assert source in config_section

    for name in ("doc/test/commands.toml", "doc/test/COMMANDS.md"):
        assert "MODEL_PATH=" not in (_ROOT / name).read_text()


@pytest.mark.parametrize("readme", ["README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md"])
def test_stream_configuration_reference(readme):
    sections = (_ROOT / readme).read_text().split("\n## ")
    reference, = (section for section in sections if "physics.engine" in section and "kit.extra_args" in section)
    for key in ("public_ip", "serve_port", "signal_port", "media_port", "ui", "startup_timeout_s"):
        assert f"`stream.{key}`" in reference
    for term in ("config/config.toml", "config/config.local.toml", "just stream check",
                 "just docker stop", "setup.local.toml", "[environment]", "ISAAC_CONFIG=lab.toml"):
        assert term in reference
