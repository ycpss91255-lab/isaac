import json
import re
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

pytestmark = pytest.mark.core
ROOT = Path(__file__).resolve().parents[3]


def test_release_badge_displays_pytest_coverage_and_version(tmp_path):
    report = tmp_path / "coverage.json"
    report.write_text(json.dumps({"totals": {"percent_covered": 87.654}}))
    badge = tmp_path / "coverage.svg"

    subprocess.run(
        [sys.executable, ROOT / "script/ci/coverage_badge.py",
         report, "v1.2.3", badge],
        check=True,
    )

    svg = ET.parse(badge).getroot()
    assert svg.attrib["aria-label"] == "coverage: 87.65% (v1.2.3)"
    assert "87.65% (v1.2.3)" in svg.itertext()


@pytest.mark.parametrize("selector", [["--group", "core"], ["--gpu"]])
def test_badge_requires_full_hosted_measurement(selector):
    result = subprocess.run(
        [ROOT / "test/assert_pytest_baseline.sh", "--coverage-badge", "v1.2.3", *selector],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2
    assert "requires the full hosted suite" in result.stderr


@pytest.mark.parametrize(("rate", "color"), [(89.999, "#97ca00"), (90, "#4c1")])
def test_badge_color_uses_unrounded_total(tmp_path, load_ci_script, rate, color):
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"totals": {"percent_covered": rate}}))
    badge = tmp_path / "badges" / "coverage.svg"
    load_ci_script("coverage_badge.py").write_badge(report, "v2.0", badge)
    svg = ET.parse(badge).getroot()
    assert svg.find("{*}title").text == "coverage: 90.00% (v2.0)"
    assert svg.findall("{*}rect")[1].get("fill") == color


def test_coverage_report_counts_namespace_packages():
    """Without it, untested scripts in __init__-less dirs (script/ci/visual_e2e/) vanish from the denominator."""
    text = (ROOT / "framework/pyproject.toml").read_text()
    report = text.split("[tool.coverage.report]", 1)[1].split("\n[", 1)[0]
    assert re.search(r"^include_namespace_packages\s*=\s*true\s*$", report, re.M)
