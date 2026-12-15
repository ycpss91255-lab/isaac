import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.docs

_ROOT = Path(__file__).resolve().parents[3]


_GUIDES = [
    "doc/operations.md", "doc/operations.zh-TW.md", "doc/operations.zh-CN.md",
    "doc/operations.ja.md",
]


@pytest.mark.parametrize("guide", _GUIDES)
def test_documented_stream_overrides(guide):
    text = (_ROOT / guide).read_text(encoding="utf-8")
    blocks = re.findall(r"^```yaml\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)
    configs = [config for config in map(yaml.safe_load, blocks) if isinstance(config, dict)]
    assert all("physics_engine" not in config for config in configs)
    streams = [config["livestream"] for config in configs if "livestream" in config]
    assert any(stream.get("ui") == "ui" for stream in streams)

    ports = next((stream["ports"] for stream in streams if "ports" in stream), {})
    assert ports.keys() == {"signal", "media", "serve", "api"}
    assert all(type(port) is int and 1 <= port <= 65535 for port in ports.values())
    assert len(set(ports.values())) == len(ports)


@pytest.mark.parametrize("guide", _GUIDES)
def test_telemetry_consent_is_only_shown_as_an_opt_in_setting(guide):
    text = (_ROOT / guide).read_text(encoding="utf-8")
    example = r'env_\d+\s*=\s*"PRIVACY_CONSENT=Y"'
    assert re.search(example, text)
    assert "PRIVACY_CONSENT=Y" not in re.sub(example, "", text)


@pytest.mark.parametrize("guide", _GUIDES)
def test_operations_guide_describes_runtime_settings(guide):
    text = (_ROOT / guide).read_text(encoding="utf-8")
    assert "config/isaac/config.local.toml" in text
    for section, key in (("physics", "engine"), ("models", "search_path"), ("kit", "extra_args")):
        assert f"{section}.{key}" in text or (f"[{section}]" in text and key in text)
