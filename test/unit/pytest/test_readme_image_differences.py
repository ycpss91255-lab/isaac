import re
from pathlib import Path

import pytest
from test_readme_multi_instance import _section_bounds

pytestmark = pytest.mark.docs

_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("path", [
    "README.md",
    "doc/README.zh-TW.md",
    "doc/README.zh-CN.md",
    "doc/README.ja.md",
])
def test_readme_compares_the_current_nvidia_image(path):
    dockerfile = (_ROOT / "Dockerfile").read_text(encoding="utf-8")
    base_image = re.search(r'^ARG BASE_IMAGE="([^"]+)"$', dockerfile, re.MULTILINE)
    assert base_image, "Dockerfile must specify a default BASE_IMAGE"

    lines = (_ROOT / path).read_text(encoding="utf-8").splitlines()
    start, end = _section_bounds(lines, "NVIDIA")
    section = "\n".join(lines[start:end])
    for term in (base_image[1], "UID", "GID", "just setup slug", "--ground", "setup_output",
                 "/issues/732", "/issues/679", "/issues/680"):
        assert term in section, f"{path} image comparison is missing {term}"
    rows = [line for line in section.splitlines() if line.startswith("|")][2:]
    assert rows and all("](" in row for row in rows)
    stages = set(re.findall(r"^FROM devel AS (\S+)$", dockerfile, re.MULTILINE))
    documented = set(re.findall(r"^just docker build -t (\S+)$", "\n".join(lines), re.MULTILINE))
    assert documented and documented <= stages
    for stage in stages:
        if f"`{stage}`" in section:
            assert stage in documented
