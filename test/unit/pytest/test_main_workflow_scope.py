import re
from fnmatch import fnmatchcase
from pathlib import Path

import pytest
import yaml
from gpu_pin import CORE_GPU_PARTS, GPU_EVENT_GUARD, GPU_JOBS, GPU_REUSABLE_PATH

pytestmark = pytest.mark.core

_MAIN = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "main.yaml"

SCOPED = {
    "docs-unit": "docs",
    "docs-readme-dev-commands": "docs",
    "docs-base-commands": "docs",
    "core-unit": "core",
    "stream-unit": "stream",
    "gui-unit": "gui",
    "headless-unit": "headless",
    "gui-runtime": "gui",
    "gui-readme-acceptance": "gui",
    **dict.fromkeys(CORE_GPU_PARTS, "core"),
    "core-official-nativepython": "core",
    "core-build": "build",
    "stream-smoke": "stream",
    "stream-visual-e2e": "stream",
    "headless-smoke": "headless",
    "headless-just-commands": "headless",
}


@pytest.fixture(scope="module")
def doc():
    return yaml.safe_load(_MAIN.read_text())


@pytest.fixture(scope="module")
def jobs(doc):
    return doc["jobs"]


def _triggers(doc):
    return doc.get("on", doc.get(True))


def _condition(job):
    expr = str(job["if"]).strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    return " ".join(expr.split())


def test_job_set_is_exactly_the_scoped_jobs_plus_changes_gate_release(jobs):
    assert set(jobs) == {
        "changes", "gate", "release", "headless-readme-acceptance",
        "stream-readme-acceptance", *SCOPED,
    }


def test_only_changes_runs_unconditionally_before_gate(jobs):
    unconditional = {name for name in jobs["gate"]["needs"] if "if" not in jobs[name]}
    assert unconditional == {"changes"}


def _concurrency_group(doc, event_name, run_id, pr_number=None):
    context = {
        "github.workflow": "CI",
        "github.event_name": event_name,
        "github.event.pull_request.number": pr_number,
        "github.ref": "refs/heads/main",
        "github.run_id": run_id,
    }

    def resolve(match):
        for name in match.group(1).split("||"):
            value = context[name.strip()]
            if value:
                return str(value)
        return ""

    return re.sub(r"\$\{\{([^{}]+)\}\}", resolve, doc["concurrency"]["group"])


def test_concurrency_groups_pull_requests_by_number(doc):
    group = _concurrency_group(doc, "pull_request", run_id=100, pr_number=42)
    assert group == _concurrency_group(doc, "pull_request", run_id=101, pr_number=42)
    assert group != _concurrency_group(doc, "pull_request", run_id=102, pr_number=43)


@pytest.mark.parametrize("event_name", ["push", "workflow_dispatch", "merge_group"])
def test_concurrency_groups_non_pr_runs_separately_on_the_same_ref(doc, event_name):
    first = _concurrency_group(doc, event_name, run_id=100)
    second = _concurrency_group(doc, event_name, run_id=101)
    assert first != second


def test_concurrency_cancels_in_progress_only_for_pull_requests(doc):
    assert "concurrency" in doc
    cancel = doc["concurrency"]["cancel-in-progress"]
    assert isinstance(cancel, str)
    assert " ".join(cancel.split()) == "${{ github.event_name == 'pull_request' }}"


def test_no_trigger_level_path_filter(doc):
    triggers = _triggers(doc)
    for name, cfg in triggers.items():
        if isinstance(cfg, dict):
            assert "paths" not in cfg, name
            assert "paths-ignore" not in cfg, name


def test_triggers_cover_pr_main_tags_and_manual_dispatch(doc):
    triggers = _triggers(doc)
    assert "pull_request" in triggers
    assert "main" in triggers["push"]["branches"]
    assert "v*" in triggers["push"]["tags"]
    assert "groups" in triggers["workflow_dispatch"]["inputs"]


def test_there_is_no_schedule_trigger(doc):
    assert "schedule" not in _triggers(doc)


def test_merge_queue_requests_checks(doc):
    assert _triggers(doc).get("merge_group") == {"types": ["checks_requested"]}


def test_changes_runs_unconditionally(jobs):
    assert "if" not in jobs["changes"]


def test_gate_needs_every_other_job_and_runs_always(jobs):
    gate = jobs["gate"]
    assert gate.get("name", "gate") == "gate"
    assert set(gate["needs"]) == set(jobs) - {"gate", "release"}
    assert _condition(gate) == "always()"


def test_gate_passes_needs_and_event_to_gate_script(jobs):
    gate = jobs["gate"]
    step = next(step for step in gate["steps"] if "script/ci/gate_result.py" in step.get("run", ""))
    env = {**gate.get("env", {}), **step.get("env", {})}
    assert env["NEEDS_JSON"] == "${{ toJSON(needs) }}"
    assert env.get("EVENT_NAME") == "${{ github.event_name }}"


@pytest.mark.parametrize("job", sorted(SCOPED))
def test_scoped_jobs_wait_for_changes_and_check_their_flag(jobs, job):
    cfg = jobs[job]
    needs = cfg["needs"] if isinstance(cfg["needs"], list) else [cfg["needs"]]
    assert "changes" in needs
    if job in {"docs-readme-dev-commands", "docs-base-commands"}:
        assert needs == ["changes"]
    expected = f"needs.changes.outputs.{SCOPED[job]} == 'true'"
    if job in GPU_JOBS:
        expected += f" && {GPU_EVENT_GUARD}"
    if job == "core-gpu-perf":  # Its full scheduling condition is pinned in test_gpu_vram_labels.
        assert f"needs.changes.outputs.{SCOPED[job]} == 'true'" in _condition(cfg)
    else:
        assert _condition(cfg) == expected


def test_only_gpu_workflow_callers_have_the_event_guard(jobs):
    gpu_callers = {
        name for name, job in jobs.items()
        if job.get("uses", "").partition("@")[0] == GPU_REUSABLE_PATH
        or fnmatchcase(job.get("uses", ""), "./.github/workflows/ci-*.yaml")
    }
    assert gpu_callers == GPU_JOBS
    for name in sorted(gpu_callers):
        assert GPU_EVENT_GUARD in _condition(jobs[name]), name
    for name in SCOPED.keys() - gpu_callers:
        assert "github.event" not in _condition(jobs[name]), name


def test_headless_unit_runs_the_hosted_group_before_smoke(jobs):
    unit = jobs["headless-unit"]
    assert unit["runs-on"] == "ubuntu-latest"
    assert any(
        step.get("run") == "./test/assert_pytest_baseline.sh --group headless"
        for step in unit["steps"]
    )
    assert "headless-unit" in jobs["headless-smoke"]["needs"]


def test_stream_smoke_is_a_stream_group_job_that_waits_for_stream_unit(jobs):
    cfg = jobs["stream-smoke"]
    assert "stream-unit" in cfg["needs"]
    assert cfg["uses"] == "./.github/workflows/ci-stream-smoke.yaml"


@pytest.mark.parametrize("job", CORE_GPU_PARTS)
def test_gpu_job_waits_for_core_unit(jobs, job):
    cfg = jobs[job]
    if job == "core-gpu-perf":
        assert {"changes", "core-unit"} <= set(cfg["needs"])
    else:
        assert sorted(cfg["needs"]) == ["changes", "core-unit"]


def test_build_receives_the_selected_stages_and_bats_skip(jobs):
    cfg = jobs["core-build"]
    assert cfg["with"]["extra_stages"] == "${{ needs.changes.outputs.stages }}"
    assert "BATS_SKIP_GROUPS=${{ needs.changes.outputs.bats_skip }}" in cfg["with"][
        "build_args"
    ]


def test_core_build_disables_gha_buildx_cache(jobs):
    assert jobs["core-build"]["with"]["disable_cache"] is True


def test_release_waits_for_gate(jobs):
    cfg = jobs["release"]
    needs = cfg["needs"] if isinstance(cfg["needs"], list) else [cfg["needs"]]
    assert "gate" in needs


def test_changes_job_forwards_the_scope_outputs_used_by_downstream_jobs(jobs):
    keys = (
        "core", "gui", "stream", "headless", "docs", "build",
        "stages", "bats_skip", "release_lane", "cold_cache",
    )
    assert jobs["changes"]["outputs"] == {
        key: "${{ steps.scope.outputs." + key + " }}" for key in keys
    }
