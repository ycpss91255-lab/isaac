import re
from pathlib import Path

import pytest
import tomllib

pytestmark = pytest.mark.docs

_ROOT = Path(__file__).resolve().parents[3]


_GUIDES = [
    "doc/operations.md", "doc/operations.zh-TW.md", "doc/operations.zh-CN.md",
    "doc/operations.ja.md",
]


@pytest.mark.parametrize("guide", _GUIDES)
def test_documented_stream_overrides(guide):
    text = (_ROOT / guide).read_text(encoding="utf-8")
    blocks = re.findall(r"^```toml\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)
    streams = [tomllib.loads(block)["stream"] for block in blocks if "[stream]" in block]
    stream, = streams
    assert {"serve_port", "signal_port", "media_port", "public_ip", "ui", "startup_timeout_s"} <= stream.keys()
    assert "just stream check" in text


@pytest.mark.parametrize("guide", _GUIDES)
def test_telemetry_consent_is_only_shown_as_an_opt_in_setting(guide):
    text = (_ROOT / guide).read_text(encoding="utf-8")
    example = r'env_\d+\s*=\s*"PRIVACY_CONSENT=Y"'
    assert re.search(example, text)
    assert "PRIVACY_CONSENT=Y" not in re.sub(example, "", text)


@pytest.mark.parametrize("guide", _GUIDES)
def test_operations_guide_describes_runtime_settings(guide):
    text = (_ROOT / guide).read_text(encoding="utf-8")
    assert "config/config.local.toml" in text
    for section, key in (("physics", "engine"), ("models", "search_path"), ("io", "plugin"), ("kit", "extra_args")):
        assert f"{section}.{key}" in text or (f"[{section}]" in text and key in text)
