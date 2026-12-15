import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
IMAGE = "ghcr.io/ycpss91255-lab/omniverse_web_viewer"
PIN = f"{IMAGE}:0.3.0"
READMES = ("README.md", "doc/README.zh-TW.md", "doc/README.zh-CN.md", "doc/README.ja.md")


def test_viewer_submodule_path_removed():
    assert not (ROOT / "web_viewer").exists()


def test_gitmodules_omits_viewer():
    gitmodules = ROOT / ".gitmodules"
    if gitmodules.exists():
        assert "web_viewer" not in gitmodules.read_text(encoding="utf-8")


def test_scripts_omit_legacy_viewer_image_tags():
    legacy_tag = re.compile(rb"omniverse_web_viewer:(latest|runtime)")
    for path in (ROOT / "script").rglob("*"):
        if path.is_file():
            for number, line in enumerate(path.read_bytes().splitlines(), 1):
                assert not legacy_tag.search(line), f"{path.relative_to(ROOT)}:{number}: {line!r}"


def test_post_run_hook_pins_published_viewer_image():
    hook = (ROOT / "script/hooks/post/run.sh").read_text(encoding="utf-8")
    assert "script/owv_image.sh" in hook
    assert '"${OWV_IMAGE}"' in hook
    default = subprocess.check_output(
        ["bash", "-c", '. script/owv_image.sh && echo "$OWV_IMAGE"'], cwd=ROOT, env={}, text=True,
    )
    assert default.strip() == PIN


def test_viewer_image_pin_has_one_source():
    source = "script/owv_image.sh"
    assert PIN in (ROOT / source).read_text()
    duplicates = subprocess.run(
        ["git", "grep", "-lF", PIN, "--", "script", f":(exclude){source}"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert duplicates.returncode == 1, duplicates.stdout or duplicates.stderr


@pytest.mark.parametrize("readme", READMES)
def test_readme_links_to_viewer_override(readme):
    text = (ROOT / readme).read_text(encoding="utf-8")
    assert "submodule update" not in text
    assert "owv:runtime" not in text
    assert not re.search(r"\bweb_viewer/", text, re.ASCII)
    operations = Path(readme).name.replace("README", "operations")
    reference = ROOT / "doc" / operations
    assert f"]({reference.relative_to((ROOT / readme).parent)})" in text
    assert "OWV_IMAGE" in reference.read_text(encoding="utf-8")
