import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

_ADR_DIR = Path(__file__).resolve().parents[3] / "doc" / "adr"


def _read_adr(number):
    matches = list(_ADR_DIR.glob(f"{number}-*.md"))
    assert len(matches) == 1, f"Expected one {number}-*.md in {_ADR_DIR}, found {matches}"
    return matches[0].read_text(encoding="utf-8")


def test_0026_names_the_replaced_adr_and_repositories():
    decision = _read_adr("0026")
    for reference in ("0018", "the model converter", "isaac_lab"):
        assert reference in decision, f"ADR-0026 must mention {reference}"


def test_0017_isaac_lab_amendment_points_to_0026():
    sections = re.split(r"^## ", _read_adr("0017"), flags=re.MULTILINE)
    assert any(
        "ADR-0026" in section
        for section in sections
        if section.startswith("Amendment: Isaac Lab")
    ), "The Isaac Lab amendment in ADR-0017 must reference ADR-0026"


def test_base_contract_links_to_archived_ros_templates():
    assert "https://github.com/ycpss91255-lab/isaac_ros_io/issues/18" in _read_adr("0017")
