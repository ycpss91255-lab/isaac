import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.core

_ROOT = Path(__file__).resolve().parents[3]
_HELPER = _ROOT / "script/ci/official_startuptests.sh"


def _gpu_inputs():
    workflow = yaml.safe_load((_ROOT / ".github/workflows/main.yaml").read_text())
    return workflow["jobs"]["core-gpu-startuptests"]["with"]


def test_gpu_job_calls_official_startuptests():
    script = _gpu_inputs()["run-script"]
    assert script == "./script/ci/gpu_integration_job.sh"
    assert _HELPER.name in (_ROOT / script).read_text()


def test_startuptests_only_need_isaac_sim(tmp_path):
    assert _HELPER.is_file(), f"Missing Isaac Sim startup suite helper: {_HELPER.name}"
    script = _HELPER.read_text()
    assert "isaaclab" not in script.lower()
    validator = re.search(r"^python3 - [^\n]+ <<'PY'\n(.*?)^PY$", script, re.M | re.S)
    assert validator is not None
    report = tmp_path / "r.xml"
    suite = '<testsuite tests="{}" skipped="{}" failures="0" errors="0"/>'
    for xml, expected_status in (
        (suite.format(0, 0), 1),
        (suite.format(4, 4), 1),
        (suite.format(4, 0), 0),
        (f"<testsuites>{suite.format(2, 2)}{suite.format(1, 0)}</testsuites>", 0),
        ('<testsuite tests="4" failures="0" errors="0">'
         + suite.format(4, 4) + "</testsuite>", 1),
    ):
        report.write_text(xml)
        result = subprocess.run([sys.executable, "-I", "-", str(report)], input=validator[1],
                                capture_output=True, text=True)
        assert result.returncode == expected_status, (xml, result.stderr)
        if expected_status:
            assert "0 passing tests" in result.stderr


def test_gpu_job_uploads_the_startuptests_directory_even_on_failure():
    gpu_inputs = _gpu_inputs()
    assert gpu_inputs["artifact-name"] == "official-tests-startuptests"
    assert gpu_inputs["artifact-path"].splitlines() == ["artifacts/startuptests"]
    assert gpu_inputs.get("artifact-when") == "always"
