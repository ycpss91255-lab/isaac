"""Check the multi-instance instructions in each localized README (isaac#289)."""

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

_ROOT = Path(__file__).resolve().parents[3]
_ADR = Path("src/doc/adr/0019-remove-same-repo-multi-instance.md")
_ISSUE = "https://github.com/ycpss91255-lab/multi_run/issues/15"
_READMES = (
    (
        "doc/operations.md",
        "multiple instances",
    ),
    (
        "doc/operations.zh-TW.md",
        "多個 instance",
    ),
    (
        "doc/operations.zh-CN.md",
        "多个 instance",
    ),
    (
        "doc/operations.ja.md",
        "複数 instance",
    ),
)


def _headings(lines):
    """Yield line number, level and title for ATX headings outside code fences."""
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
    """Find the matching heading and the first line outside its section."""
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


def test_readme_links_to_localized_operations(readme):
    path = readme[0]
    if path.name == "operations.md":
        entry = _ROOT / "README.md"
    else:
        entry = path.with_name(path.name.replace("operations.", "README.", 1))
    target = path.relative_to(entry.parent).as_posix()
    assert f"]({target})" in entry.read_text(encoding="utf-8")


def test_links_to_existing_adr(readme):
    path = readme[0]
    section = _section(readme)
    target = Path("..") / _ADR
    assert "ADR-0019" in section
    assert re.search(r"\[[^\]]+\]\(" + re.escape(target.as_posix()) + r"\)", section)
    assert (path.parent / target).resolve().is_file()


def test_mentions_multi_run_and_links_to_issue_15(readme):
    section = _section(readme)
    assert "multi_run#15" in section
    assert re.search(r"\[[^\]]+\]\(" + re.escape(_ISSUE) + r"\)", section)


def test_documents_per_instance_cache_and_project(readme):
    section = _section(readme)
    per_instance = (
        r"\b(each|every|per|own|separate|distinct|unique|dedicated|isolated)\b"
        r"|每|各|獨立|独立|個別|个别|不同|分離|分离|ごと|別々|専用|異なる"
    )
    assert "isaac-sim/" in section
    assert re.search(per_instance, section, re.IGNORECASE)
    assert "compose" in section.casefold()
    assert re.search(r"(?<![\w-])-p(?![\w-])", section, re.ASCII)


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
