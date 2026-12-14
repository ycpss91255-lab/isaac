import copy
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from gpu_pin import GPU_JOBS

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "script/ci/check_release_gates.py"
WORKFLOW = ROOT / ".github/workflows/main.yaml"


@pytest.fixture(scope="module")
def check():
    spec = importlib.util.spec_from_file_location("check_release_gates", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check


@pytest.fixture(scope="module")
def main_workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


@pytest.fixture
def workflow(main_workflow):
    return copy.deepcopy(main_workflow)


def test_main_workflow_passes(check, main_workflow):
    assert check(main_workflow) == []


@pytest.mark.parametrize("job", ["gate", "release"])
def test_required_job_is_missing(check, workflow, job):
    del workflow["jobs"][job]
    assert f"workflow must define the {job} job" in check(workflow)


@pytest.mark.parametrize("needs", [["changes"], "aggregate"])
def test_release_needs_gate(check, workflow, needs):
    workflow["jobs"]["release"]["needs"] = needs
    assert "release.needs must include gate" in check(workflow)


def test_release_accepts_gate_as_string(check, workflow):
    workflow["jobs"]["release"]["needs"] = "gate"
    assert check(workflow) == []


@pytest.mark.parametrize(("job", "value"), [
    ("release", True),
    ("release", "${{ inputs.allow_failure }}"),
    ("gate", False),
])
def test_job_must_omit_continue_on_error(check, workflow, job, value):
    workflow["jobs"][job]["continue-on-error"] = value
    assert f"{job} must omit continue-on-error" in check(workflow)


@pytest.mark.parametrize(("job", "condition", "violation"), [
    ("release", "always()", "release.if must not use always()"),
    ("release", "!cancelled()", "release.if must contain needs.gate.result == 'success'"),
    ("core-unit", "${{ always() }}", "core-unit.if must not use always()"),
])
def test_job_condition(check, workflow, job, condition, violation):
    workflow["jobs"][job]["if"] = condition
    assert violation in check(workflow)


def test_release_requires_if(check, workflow):
    del workflow["jobs"]["release"]["if"]
    assert "release.if must contain needs.gate.result == 'success'" in check(workflow)


@pytest.mark.parametrize("job", [*sorted(GPU_JOBS), "core-unit"])
def test_gate_needs_every_upstream_job(check, workflow, job):
    workflow["jobs"]["gate"]["needs"].remove(job)
    assert f"gate.needs must include {job}" in check(workflow)


def test_gate_needs_existing_jobs(check, workflow):
    workflow["jobs"]["gate"]["needs"].append("nonexistent")
    assert "gate.needs references unknown job nonexistent" in check(workflow)


@pytest.mark.parametrize("mutation", ["remove", "if", "continue-on-error", "echo"])
def test_gate_requires_unconditional_result_step(check, workflow, mutation):
    steps = workflow["jobs"]["gate"]["steps"]
    step = next(step for step in steps if "script/ci/gate_result.py" in step.get("run", ""))
    if mutation == "remove":
        steps.remove(step)
    elif mutation == "echo":
        step["run"] = "echo script/ci/gate_result.py"
    else:
        step[mutation] = True
    violation = "gate must run script/ci/gate_result.py without if or continue-on-error"
    assert violation in check(workflow)


@pytest.mark.parametrize("job", ["release", "gate"])
def test_steps_must_omit_continue_on_error(check, workflow, job):
    workflow["jobs"][job]["steps"][0]["continue-on-error"] = True
    assert f"{job}.steps[0] must omit continue-on-error" in check(workflow)


@pytest.mark.parametrize("condition", ["always()", True, "true", "${{ true }}"])
def test_release_step_condition(check, workflow, condition):
    workflow["jobs"]["release"]["steps"][0]["if"] = condition
    assert "release.steps[0].if must not use always() or bare true" in check(workflow)


def test_cli_exit_codes(workflow, tmp_path):
    workflow["jobs"]["release"]["needs"].remove("gate")
    path = tmp_path / "main.yaml"
    path.write_text(yaml.safe_dump(workflow), encoding="utf-8")
    invalid = subprocess.run(
        [sys.executable, SCRIPT, path], cwd=tmp_path, capture_output=True, text=True, check=False,
    )
    assert invalid.returncode == 1
    assert "release.needs must include gate" in invalid.stderr

    valid = subprocess.run(
        [sys.executable, SCRIPT], cwd=tmp_path, capture_output=True, text=True, check=False,
    )
    assert valid.returncode == 0, valid.stderr
