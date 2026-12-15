import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

_ROOT = Path(__file__).resolve().parents[3]
_READMES = {
    "README.md": "Configuration",
    "doc/README.zh-TW.md": "設定",
    "doc/README.zh-CN.md": "配置",
    "doc/README.ja.md": "設定",
}
_KEYS = (
    "stream.public_ip", "stream.serve_port", "stream.signal_port", "stream.media_port",
    "stream.ui", "stream.startup_timeout_s", "physics.engine", "models.search_path",
    "io.plugin", "kit.extra_args",
)
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐✅❌]")


def _chapter(readme):
    text = (_ROOT / readme).read_text(encoding="utf-8")
    match = re.search(rf"^## {_READMES[readme]}\n(.*?)(?=^## )", text, re.MULTILINE | re.DOTALL)
    assert match, f"{readme} has no chapter titled {_READMES[readme]}"
    return match[1]


@pytest.mark.parametrize("readme", _READMES)
def test_chapter_has_one_subsection_per_scenario(readme):
    assert len(re.findall(r"^### ", _chapter(readme), re.MULTILINE)) == 5


@pytest.mark.parametrize("readme", _READMES)
def test_every_key_has_a_row_with_key_default_values_and_description(readme):
    rows = re.findall(r"^\| `([a-z_.]+)` \|(.*)\|$", _chapter(readme), re.MULTILINE)
    documented = {key: cells for key, cells in rows}
    assert set(_KEYS) <= documented.keys()
    for key in _KEYS:
        assert documented[key].count("|") == 2, f"{readme} {key} needs default, accepted values and description"
    assert len(re.findall(r"^\| --- \| --- \| --- \| --- \|$", _chapter(readme), re.MULTILINE)) >= 5


@pytest.mark.parametrize("readme", _READMES)
def test_chapter_documents_files_priority_and_port_conflicts(readme):
    chapter = _chapter(readme)
    for term in ("config/config.toml", "config/config.local.toml", "--config", "ISAAC_CONFIG",
                 "setup.local.toml", "just stream check"):
        assert term in chapter
    assert chapter.index("--config") < chapter.index("ISAAC_CONFIG") < chapter.index("setup.local.toml")


@pytest.mark.parametrize("readme", _READMES)
def test_chapter_explains_host_yaml_migration(readme):
    _, legacy_file, after = _chapter(readme).partition("`config/host.yaml`")
    assert legacy_file
    migration = after.partition("\n### ")[0]
    for term in ("network.public_ip", "livestream.ports", "livestream.ui", "api"):
        assert term in migration
    assert re.search(r"`physics_engine`.*?`\[physics\]`.*?`engine`", migration, re.DOTALL)
    default = r"(?:default|預設值?|默认值?|既定値?)"
    assert re.search(rf"{default}[^`.。\n]*`physx`|`physx`[^`.,。\n]*{default}", migration, re.I)
    assert '`engine = "newton"`' in migration
    assert not re.search(r"changed from `physx` to `newton`|`physx` 改[為为] `newton`|"
                         r"`physx` から `newton` に変わ", migration, re.I)


@pytest.mark.parametrize(("readme", "empty", "comments", "defaults"), [
    ("README.md", "empty", "comment", "defaults"),
    ("doc/README.zh-TW.md", "空", "註解", "預設值"),
    ("doc/README.zh-CN.md", "空", "注释", "默认值"),
    ("doc/README.ja.md", "空", "コメント", "既定値"),
])
def test_empty_override_keeps_defaults_and_is_listed_at_startup(readme, empty, comments, defaults):
    terms = ("config/config.local.toml", empty, comments, defaults, "[config] read:")
    assert any(all(term in paragraph.lower() for term in terms)
               for paragraph in _chapter(readme).split("\n\n"))


@pytest.mark.parametrize("readme", _READMES)
def test_chapter_links_only_isaac_ros_io_and_has_no_emoji(readme):
    chapter = _chapter(readme)
    repos = set(re.findall(r"github\.com/ycpss91255-lab/([\w.-]+)", chapter))
    assert repos <= {"isaac_ros_io"}
    assert not _EMOJI.search(chapter)


def test_chapters_have_the_same_structure():
    shapes = {
        readme: (
            len(re.findall(r"^### ", _chapter(readme), re.MULTILINE)),
            len(re.findall(r"^\| `", _chapter(readme), re.MULTILINE)),
            len(re.findall(r"^```", _chapter(readme), re.MULTILINE)),
        )
        for readme in _READMES
    }
    assert len(set(shapes.values())) == 1, shapes


_EXIT_ONE = {
    "README.md": "exits with code 1",
    "doc/README.zh-TW.md": "結束碼 1",
    "doc/README.zh-CN.md": "退出码 1",
    "doc/README.ja.md": "終了コード 1",
}


@pytest.mark.parametrize("readme", _READMES)
def test_chapter_documents_check_exit_code_when_a_port_is_busy(readme):
    paragraph, = (part for part in _chapter(readme).split("\n\n") if "just stream check" in part and "5174" in part)
    assert _EXIT_ONE[readme] in paragraph
