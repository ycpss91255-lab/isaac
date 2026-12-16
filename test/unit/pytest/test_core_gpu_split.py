import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from gpu_pin import CORE_GPU_PARTS, GPU_REUSABLE
from test_official_pythontests import HELPER, _prepare_bucket_runner
from test_workflow_pins import _RUN_ATTEMPT, _RUN_ID, _run_gpu_job

pytestmark = pytest.mark.core

MAIN = Path(__file__).resolve().parents[3] / ".github/workflows/main.yaml"


@pytest.fixture(scope="module")
def jobs():
    return yaml.safe_load(MAIN.read_text())["jobs"]


def test_gate_waits_for_all_six_core_gpu_jobs(jobs):
    assert CORE_GPU_PARTS["core-gpu-perf"] == "perf"
    assert CORE_GPU_PARTS.keys() <= jobs.keys()
    assert CORE_GPU_PARTS.keys() <= set(jobs["gate"]["needs"])


@pytest.mark.parametrize(("job_id", "part"), CORE_GPU_PARTS.items())
def test_job_dispatches_its_part_with_time_for_teardown(jobs, job_id, part):
    job = jobs[job_id]
    assert job["uses"] == GPU_REUSABLE
    inputs = job["with"]
    assert inputs["run-script"] == "./script/ci/gpu_integration_job.sh"
    assignments = [
        line for line in inputs["script-env"].splitlines() if line.startswith("ISAAC_GPU_PART=")
    ]
    assert assignments == [f"ISAAC_GPU_PART={part}"]
    timeout = inputs["timeout-minutes"]
    step_timeout = inputs["step-timeout-minutes"]
    assert type(timeout) is int and type(step_timeout) is int
    assert 0 < step_timeout < timeout


@pytest.mark.parametrize("job_id", CORE_GPU_PARTS)
def test_runner_labels_select_one_vram_tier(jobs, job_id):
    labels = json.loads(jobs[job_id]["with"]["runner-labels"])
    assert isinstance(labels, list) and all(isinstance(label, str) for label in labels)
    assert {"self-hosted", "gpu"} <= set(labels)
    tiers = [label for label in labels if label.startswith("vram-gb-")]
    assert len(tiers) == 1 and re.fullmatch(r"vram-gb-(1|2|4|8|12|16|32|all)", tiers[0]), tiers


def test_artifacts_and_teardown_are_isolated_within_one_run(jobs):
    for job_id in CORE_GPU_PARTS:
        inputs = jobs[job_id]["with"]
        assert bool(inputs.get("artifact-name")) == bool(inputs.get("artifact-path", "").strip()), job_id
    filters = []
    names = []
    for job_id, part in CORE_GPU_PARTS.items():
        inputs = jobs[job_id]["with"]
        reap_filter = inputs["reap-container-filter"]
        assert reap_filter == (
            "label=com.docker.compose.project=isaac-baseline-"
            "${{ github.run_id }}-${{ github.run_attempt }}-" + part
        )
        filters.append(reap_filter)
        if part in {"pytest", "perf"}:
            assert "artifact-name" not in inputs
            continue
        assert inputs["artifact-when"] == "always"
        assert inputs["artifact-name"] == f"official-tests-{part}"
        names.append(inputs["artifact-name"])
    assert len(set(filters)) == len(CORE_GPU_PARTS)
    assert len(set(names)) == len(CORE_GPU_PARTS) - 2


@pytest.mark.parametrize(("part", "suite_calls"), [
    ("pytest", [["uid_matrix.sh"], ["assert_pytest_baseline.sh", "--gpu"]]),
    ("perf", [["assert_pytest_baseline.sh", "--gpu"]]),
    ("startuptests", [["official_startuptests.sh"]]),
    ("pythontests-asset", [["official_pythontests.sh", "asset", "deprecated"]]),
    ("pythontests-core", [["official_pythontests.sh", "core"]]),
    ("pythontests-sensors", [["official_pythontests.sh", "sensors"]]),
])
def test_part_builds_test_and_runs_only_its_suite(tmp_path, part, suite_calls):
    project, calls = _run_gpu_job(tmp_path, f"ISAAC_GPU_PART={part}")
    assert calls == [
        ["setup.sh", "set", "deploy.gpu_mode", "force", "--local"],
        ["setup.sh", "apply"],
        ["build.sh", "-t", "test"],
        *suite_calls,
    ]
    assert project == f"isaac-baseline-{_RUN_ID}-{_RUN_ATTEMPT}-{part}"
    if part in {"pytest", "perf"}:
        expected = "perf" if part == "perf" else "not perf"
        assert (tmp_path / "mark-expr").read_text().splitlines() == [expected]
    targets = (tmp_path / "cache-targets").read_text().splitlines()
    run_dir = f"run-{_RUN_ID}-{_RUN_ATTEMPT}-{part}"
    assert [Path(target).parent.name for target in targets] == [run_dir, run_dir]


def test_unknown_part_fails_and_lists_valid_parts(tmp_path):
    with pytest.raises(subprocess.CalledProcessError) as error:
        _run_gpu_job(tmp_path, "ISAAC_GPU_PART=unknown")
    words = re.findall(r"[\w-]+", error.value.stdout + error.value.stderr)
    assert {"all", *CORE_GPU_PARTS.values()} <= set(words)


@pytest.mark.parametrize("buckets", [
    ["asset", "deprecated"], ["deprecated"], ["core"], ["sensors"],
])
def test_official_pythontests_runs_requested_buckets_only(tmp_path, monkeypatch, buckets):
    _prepare_bucket_runner(tmp_path, monkeypatch)
    subprocess.run(["bash", HELPER, *buckets], cwd=tmp_path, check=True)
    assert (tmp_path / "calls").read_text().splitlines() == buckets


def test_official_pythontests_rejects_unknown_bucket(tmp_path, monkeypatch):
    _prepare_bucket_runner(tmp_path, monkeypatch)
    result = subprocess.run(["bash", HELPER, "asset", "unknown"], cwd=tmp_path)
    assert result.returncode != 0
    calls = tmp_path / "calls"
    assert not calls.exists() or "unknown" not in calls.read_text().splitlines()
