import re
import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
GUIDES = (
    "README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md",
    "doc/operations.md", "doc/operations.zh-TW.md", "doc/operations.zh-CN.md", "doc/operations.ja.md",
)


@pytest.mark.parametrize("guide", GUIDES)
def test_guide_documents_shipped_physics_engine(guide):
    content = (ROOT / guide).read_text(encoding="utf-8")
    with (ROOT / "config/config.toml").open("rb") as config:
        shipped_engine = tomllib.load(config)["physics"]["engine"]
    defaults = re.findall(r'^\| `physics\.engine` \| `"(\w+)"` \|', content, re.MULTILINE)
    assert defaults == [shipped_engine]
    assert shipped_engine == "physx"

    prose = " ".join(content.lower().split())
    for claim in ("default newton", "newton by default", "預設的 newton", "默认的 newton",
                  "既定の newton", "默认使用 newton", "預設使用 newton"):
        assert claim not in prose
