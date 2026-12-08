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
def test_model_mount_guide_links_to_asset_repository(readme):
    sections = (_ROOT / readme).read_text(encoding="utf-8").split("\n## ")
    assert any(
        "setup.isaac_sample.toml" in section
        and "MODEL_PATH" in section
        and "](https://github.com/ycpss91255-lab/sim_asset)" in section
        for section in sections
    )
