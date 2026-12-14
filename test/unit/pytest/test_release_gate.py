import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from gpu_pin import CORE_GPU_PARTS, GPU_REUSABLE

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github/workflows"


@pytest.fixture(scope="module")
def jobs():
    return yaml.safe_load((WORKFLOWS / "main.yaml").read_text())["jobs"]


def scope(event, ref):
    return subprocess.run(
        [sys.executable, ROOT / "script/ci/changed_groups.py"],
        env={"PATH": os.environ["PATH"], "EVENT_NAME": event, "GITHUB_REF": ref},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(("event", "ref", "lane", "cold"), [
    ("push", "refs/tags/v1.2.0-rc1", "full", "1"),
    ("push", "refs/tags/v1.2.3-rc12", "full", "1"),
    ("push", "refs/tags/v1.2.3", "full", "1"),
    ("push", "refs/tags/v1.2.0", "formal", "0"),
    ("push", "refs/tags/v2.0.0", "formal", "0"),
    ("push", "refs/heads/v1.2.0-rc1", "none", "0"),
    ("workflow_dispatch", "refs/tags/v1.2.0-rc1", "none", "0"),
    ("workflow_dispatch", "refs/tags/v1.2.0", "none", "0"),
])
def test_tag_selects_release_lane_and_gpu_cache(event, ref, lane, cold):
    result = scope(event, ref)
    assert result.returncode == 0, result.stderr
    outputs = dict(line.split("=", 1) for line in result.stdout.splitlines())
    assert outputs.get("release_lane") == lane, outputs
    assert outputs.get("cold_cache") == cold, outputs
    assert outputs["promotion"] == ("true" if lane == "formal" else "false")
    if lane == "full":
        assert outputs["groups"] == "core,gui,stream,headless,docs"
        assert outputs["build"] == "true"
        assert outputs["bats_skip"] == ""
    if lane == "formal":
        assert outputs["groups"] == ""
        assert outputs["build"] == outputs["docs"] == outputs["stream"] == outputs["core"] == "false"


def test_invalid_release_tag_stops_selection():
    result = scope("push", "refs/tags/v1.2.0-rcoops")
    assert result.returncode != 0
    assert "v1.2.0-rcoops" in result.stderr


def test_release_reads_the_selected_lane_and_waits_for_a_green_gate(jobs):
    assert jobs["changes"]["outputs"].get("release_lane") == "${{ steps.scope.outputs.release_lane }}"
    assert set(jobs["release"]["needs"]) == {"changes", "gate"}
    assert " ".join(jobs["release"]["if"].split()) == (
        "!cancelled() && needs.gate.result == 'success' && "
        "(needs.changes.outputs.release_lane == 'full' || needs.changes.outputs.release_lane == 'formal')"
    )
    steps = jobs["release"]["steps"]
    verify = next(i for i, step in enumerate(steps) if "verify-tag-on-main.sh" in step.get("run", ""))
    package = next(i for i, step in enumerate(steps) if "release_archives.sh" in step.get("run", ""))
    publish = next(i for i, step in enumerate(steps) if step.get("uses", "").startswith("softprops/action-gh-release@"))
    assert verify < package < publish
    assert steps[package]["env"]["RELEASE_LANE"] == "${{ needs.changes.outputs.release_lane }}"
    assert steps[publish]["with"]["fail_on_unmatched_files"] is True


def test_docs_unit_runs_the_readme_install_and_setup(jobs):
    runs = [step.get("run", "") for step in jobs["docs-unit"]["steps"]]
    assert "bash script/ci/readme_setup.sh" in runs
    assert jobs["docs-unit"]["permissions"] == {"contents": "read"}


@pytest.mark.parametrize("name", [
    *CORE_GPU_PARTS, "gui-runtime", "gui-readme-acceptance", "core-official-nativepython",
    "stream-smoke", "stream-visual-e2e", "headless-smoke",
])
def test_cold_flag_reaches_gpu_script_env(jobs, name):
    changes = jobs["changes"]["outputs"]
    assert changes.get("cold_cache") == "${{ steps.scope.outputs.cold_cache }}"
    job = jobs[name]
    flag = "needs.changes.outputs.cold_cache"
    if job["uses"].startswith("./"):
        assert job.get("with", {}).get("cold_cache") == "${{ " + flag + " }}"
        child = yaml.safe_load((ROOT / job["uses"]).read_text())
        inputs = child[True]["workflow_call"]["inputs"]
        assert inputs["cold_cache"]["type"] == "string"
        flag = "inputs.cold_cache"
        job = child["jobs"][name]
    assert job["uses"] == GPU_REUSABLE
    assignment = "${{ " + flag + " == '1' && 'ISAAC_CI_COLD_CACHE=1' || '' }}"
    assert assignment in job["with"]["script-env"].splitlines()


@pytest.mark.parametrize(("job", "result", "expected_rc"), [
    ("stream-visual-e2e", "success", 0),
    ("stream-visual-e2e", "failure", 1),
    ("stream-visual-e2e", "cancelled", 1),
    ("stream-visual-e2e", "skipped", 1),
    ("stream-visual-e2e", None, 1),
    ("core-gpu", None, 1),
    ("core-gpu-perf", "skipped", 1),
    ("headless-readme-acceptance", "skipped", 1),
    ("headless-unit", None, 1),
    ("core-build", "skipped", 1),
])
def test_full_release_requires_results_from_the_whole_gate(jobs, job, result, expected_rc):
    needs = {name: {"result": "success"} for name in jobs["gate"]["needs"]}
    needs["changes"]["outputs"] = {"release_lane": "full"}
    if result is None:
        del needs[job]
    else:
        needs[job]["result"] = result
    proc = subprocess.run(
        [sys.executable, ROOT / "script/ci/gate_result.py"],
        env={"NEEDS_JSON": json.dumps(needs), "EVENT_NAME": "push"},
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == expected_rc, proc.stdout
    if expected_rc:
        assert job in proc.stdout
