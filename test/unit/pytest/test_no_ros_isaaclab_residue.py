"""Guard the active guides, image smoke checks, and UID matrix scope."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

_ROOT = Path(__file__).resolve().parents[3]
_DOCS = _ROOT / "src" / "doc"
_RETIRED_GUIDE = _DOCS / ("action_graph_" + "setup.md")


def test_action_graph_guide_is_absent():
    assert not _RETIRED_GUIDE.exists()


def test_active_docs_and_readmes_do_not_reference_action_graph_guide():
    candidates = [
        *_DOCS.rglob("*"),
        *_ROOT.glob("README*"),
        *(_ROOT / "doc").glob("README*"),
    ]
    references = sorted(
        path.relative_to(_ROOT)
        for path in candidates
        if path.is_file()
        and path != _RETIRED_GUIDE
        and _DOCS / "adr" not in path.parents
        and _RETIRED_GUIDE.name.encode() in path.read_bytes()
    )
    assert not references, references


def test_image_smoke_omits_ros_extension():
    smoke = _ROOT / "test/bats/smoke/isaac_smoke.bats"
    extension = "isaacsim." + "ros2"
    assert extension not in smoke.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "relative_path",
    ["script/ci/uid_matrix.sh", "test/bats/smoke/uid_matrix_spec.bats"],
)
def test_uid_matrix_omits_lab_path(relative_path):
    variable = "ISAAC" + "LAB_PATH"
    assert variable not in (_ROOT / relative_path).read_text(encoding="utf-8")
