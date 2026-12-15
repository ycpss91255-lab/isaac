import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

_ROOT = Path(__file__).resolve().parents[3]
_ADR = Path("adr/0019-remove-same-repo-multi-instance.md")
_READMES = (
    (
        "doc/operations.md",
        "one simulation per checkout",
    ),
    (
        "doc/operations.zh-TW.md",
        "每個 checkout 執行一個模擬",
    ),
    (
        "doc/operations.zh-CN.md",
        "每个 checkout 运行一个模拟",
    ),
    (
        "doc/operations.ja.md",
        "checkout ごとに 1 つのシミュレーション",
    ),
)


def _headings(lines):
    fence = ""
    for index, line in enumerate(lines):
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
        elif marker:
            fence = marker[1]
        else:
            heading = re.match(r"^ {0,3}(#{1,6})[ \t]+(.+)$", line)
            if heading:
                yield index, len(heading[1]), heading[2]


def _section_bounds(lines, phrase):
    headings = _headings(lines)
    for start, level, title in headings:
        if phrase.casefold() in title.casefold():
            end = next((i for i, depth, _ in headings if depth <= level), len(lines))
            return start, end
    pytest.fail(f"Missing README heading containing {phrase!r}")


@pytest.fixture(params=_READMES, ids=[row[0] for row in _READMES])
def readme(request):
    filename, multi_title = request.param
    path = _ROOT / filename
    lines = path.read_text(encoding="utf-8").splitlines()
    return path, lines, multi_title


def _section(readme):
    _, lines, title = readme
    start, end = _section_bounds(lines, title)
    return "\n".join(lines[start:end])


@pytest.fixture
def entry(readme):
    path = readme[0]
    if path.name == "operations.md":
        return _ROOT / "README.md"
    return path.with_name(path.name.replace("operations.", "README.", 1))


def test_readme_links_to_localized_operations(readme, entry):
    path = readme[0]
    target = path.relative_to(entry.parent).as_posix()
    assert f"]({target})" in entry.read_text(encoding="utf-8")


def _assert_checkout_guidance(text):
    assert "sha-256" in text.casefold() and "12" in text
    assert "checkout_identity.sh show" in text
    assert "isaac-<dir>-<hash>" not in text
    sentences = re.split(r"(?<=[.!?])\s+|[。！？]", text)
    assert any("guard" in s.casefold() and "`just setup slug`" in s for s in sentences)
    assert any(
        "isolate" in s and re.search(r"\balias\b|別名|别名|エイリアス", s, re.I)
        for s in sentences
    )


def test_readme_slug_row_explains_name_and_lookup(entry):
    rows = entry.read_text(encoding="utf-8").splitlines()
    row, = (row for row in rows if row.lstrip().startswith("|") and "`just setup slug`" in row)
    _assert_checkout_guidance(row)


def test_operations_explains_guard_remedy_and_isolate_alias(readme):
    _, lines, _ = readme
    assert all("isaac-<dir>-<hash>" not in line for line in lines)
    guidance, = (
        line for line in lines if "checkout_identity.sh show" in line and "`just setup slug`" in line
    )
    _assert_checkout_guidance(guidance)


def test_links_to_existing_adr(readme):
    path = readme[0]
    section = _section(readme)
    assert "ADR-0019" in section
    assert re.search(r"\[[^\]]+\]\(" + re.escape(_ADR.as_posix()) + r"\)", section)
    assert (path.parent / _ADR).resolve().is_file()


def test_operations_documents_current_checkout_setup(readme):
    assert "`just setup slug`" in _section(readme)
    _, lines, _ = readme
    guide = "\n".join(lines)
    for historical_detail in ("multi_run/issues/15", "multi_run/issues/44", "2026-05-21"):
        assert historical_detail not in guide


def test_documents_per_instance_cache_and_project(readme):
    section = _section(readme)
    per_instance = (
        r"\b(each|every|per|own|separate|distinct|unique|dedicated|isolated)\b"
        r"|每|各|獨立|独立|個別|个别|不同|分離|分离|ごと|別々|専用|異なる"
    )
    assert "isaac-sim/" in section
    assert re.search(per_instance, section, re.IGNORECASE)
    assert "`docker compose -p <name> down`" in section


def test_headless_runs_need_no_port_overrides(readme):
    section = _section(readme)
    sentences = re.split(r"(?<=[.!?])\s+|[。！？]|\n\s*\n", section)
    port = r"ports?|埠|端口|ポート"
    unnecessary = (
        r"\b(no|without|unnecessary|unchanged|skip)\b|n[o’']t\b"
        r"|不必|不用|不需|無需|无需|不須|不须|無須|无须|毋須|免|不要"
        r"|必要.{0,4}(ない|ありません)"
    )
    assert any(
        re.search(r"\bheadless\b", sentence, re.ASCII)
        and re.search(port, sentence, re.IGNORECASE)
        and re.search(unnecessary, sentence, re.IGNORECASE)
        for sentence in sentences
    ), "Explain that headless runs need no port overrides"


def test_section_omits_personal_identifiers(readme):
    section = _section(readme)
    patterns = (
        r"/(?:home|Users)/\w+",
        r"[\w.+-]+@[\w-]+\.[\w.-]+",
        r"\b\w+@[\w.-]+\b",
    )
    for pattern in patterns:
        assert not re.search(pattern, section)


def test_operations_uses_just_for_setup_apply(readme):
    _, lines, _ = readme
    guide = "\n".join(lines)
    assert "./script/setup.sh apply" not in guide
    assert "just docker setup apply" in guide
