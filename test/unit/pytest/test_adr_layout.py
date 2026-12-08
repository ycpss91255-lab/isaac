import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
ADR_DIR = ROOT / "doc" / "adr"


def test_only_scripts_remain_in_nested_workspace():
    src = ROOT / "src"
    unexpected = sorted(
        path.relative_to(src)
        for path in src.rglob("*")
        if (path.is_file() or path.is_symlink())
        and path.relative_to(src).parts[:1] != ("script",)
    )
    assert not unexpected, unexpected


def test_local_links_in_decisions_resolve():
    decisions = sorted(ADR_DIR.glob("*.md"))
    assert decisions
    for decision in decisions:
        for href in re.findall(r"\]\(([^)]+)\)", decision.read_text(encoding="utf-8")):
            url = urlsplit(href)
            if url.path and not url.scheme and not url.netloc:
                assert (decision.parent / url.path).exists(), (decision.name, href)


@pytest.mark.parametrize("readme", [
    "README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md",
])
def test_readme_links_to_base_contract(readme):
    path = ROOT / readme
    links = re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8"))
    contract = ADR_DIR / "0017-isaac-base-repo-convergence-contract.md"
    assert contract.is_file()
    assert any((path.parent / link).resolve() == contract for link in links)
