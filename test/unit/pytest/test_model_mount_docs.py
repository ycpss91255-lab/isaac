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
        and "MODEL_PATH" in section
        and "setup.isaac_sample.toml" in section
        and "[[volumes]]" in section
        and "[environment]" in section
        and "env_10" in section
        for section in sections
    )
