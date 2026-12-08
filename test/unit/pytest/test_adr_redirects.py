import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.docs

ADR_DIR = Path(__file__).resolve().parents[3] / "src/doc/adr"


@pytest.mark.parametrize(
    ("number", "current"),
    [
        ("0006", "framework/isaac_devkit/sensor_dispatch.py"),
        ("0007", "framework/isaac_devkit/driver.py"),
        ("0008", "framework/isaac_devkit/scene.py"),
        ("0010", "framework/isaac_devkit/driver.py"),
        ("0011", ".github/workflows/main.yaml"),
        ("0012", ".github/workflows/main.yaml"),
        ("0013", "doc/test/TEST.md"),
        ("0014", "Dockerfile"),
        ("0016", "src/doc/adr/0019-remove-same-repo-multi-instance.md"),
        ("0017", "framework/isaac_devkit/driver.py"),
        ("0018", "src/doc/adr/0026-drop-isaac-lab-dependency.md"),
        ("0019", "script/hooks/pre/run.sh"),
        ("0020", "src/doc/adr/0026-drop-isaac-lab-dependency.md"),
        ("0024", "framework/isaac_devkit/sensor_dispatch.py"),
        ("0025", "framework/isaac_devkit/output.py"),
    ],
)
def test_decision_links_to_its_history_and_current_contract(number, current):
    decision, = ADR_DIR.glob(f"{number}-*.md")
    links = re.findall(r"\]\(([^)]+)\)", decision.read_text(encoding="utf-8"))
    history = (
        r"https://github\.com/[^/]+/[^/]+/blob/[0-9a-f]{40}/src/doc/adr/"
        + re.escape(decision.name)
    )
    assert any(re.fullmatch(history, link) for link in links), decision.name

    target = ADR_DIR.parents[2] / current
    assert target.is_file()
    assert any((ADR_DIR / link).resolve() == target for link in links), current


@pytest.mark.parametrize(
    ("number", "issue"),
    [("0017", "isaac_ros_io/issues/18"), ("0020", "software_factory/issues/617")],
)
def test_decision_links_to_archived_material(number, issue):
    decision, = ADR_DIR.glob(f"{number}-*.md")
    links = re.findall(r"\]\(([^)]+)\)", decision.read_text(encoding="utf-8"))
    assert f"https://github.com/ycpss91255-lab/{issue}" in links


@pytest.mark.parametrize(
    ("number", "section"),
    [
        ("0016", "one-image-and-one-compose-project-per-checkout"),
        ("0025", "startup-plugin-isaac_io_plugin"),
    ],
)
def test_decision_links_to_operations_guide(number, section):
    decision, = ADR_DIR.glob(f"{number}-*.md")
    links = re.findall(r"\]\(([^)]+)\)", decision.read_text(encoding="utf-8"))
    assert f"../../../doc/operations.md#{section}" in links
