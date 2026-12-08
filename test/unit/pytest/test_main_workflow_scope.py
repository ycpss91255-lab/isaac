"""Shape of `.github/workflows/main.yaml` after the scope split (isaac#434).

Structural guards for the things a path-filtered CI can silently get wrong:

* no workflow-level `paths:` filter: GitHub leaves a required check pending
  forever when the whole workflow is skipped by a trigger filter, so the
  filtering happens in the `changes` job instead;
* `gate` needs every other job and runs `always()`, so a skipped job cannot
  hold the required check and a failed one cannot slip through;
* every scoped job is gated on its own group flag from `changes`, the GPU
  jobs included, so a docs-only PR never reaches the GPU runner;
* release waits for `gate`, and a tag runs every group.
"""

from pathlib import Path
import re

import pytest
import yaml

from gpu_pin import CORE_GPU_PARTS

pytestmark = pytest.mark.core

_MAIN = Path(__file__).resolve().parents[3] / ".github" / "workflows" / "main.yaml"

SCOPED = {
    "docs-unit": None,
    "core-unit": "core",
    "stream-unit": "stream",
    "gui-unit": "gui",
    "gui-runtime": "gui",
    **dict.fromkeys(CORE_GPU_PARTS, "core"),
    "core-official-nativepython": "core",
    "core-build": "build",
    "stream-smoke": "stream",
    "stream-visual-e2e": "stream",
    "headless-smoke": "headless",
}


@pytest.fixture(scope="module")
def doc():
    return yaml.safe_load(_MAIN.read_text())


@pytest.fixture(scope="module")
def jobs(doc):
    return doc["jobs"]


def _triggers(doc):
    # PyYAML (YAML 1.1) parses the bare key `on` as boolean True.
    return doc.get("on", doc.get(True))


def _condition(job):
    expr = str(job["if"]).strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    return " ".join(expr.split())


def test_job_set_is_exactly_the_scoped_jobs_plus_changes_gate_release(jobs):
    assert set(jobs) == {"changes", "gate", "release", *SCOPED}


def test_only_changes_and_docs_unit_run_unconditionally_before_gate(jobs):
    unconditional = {name for name in jobs["gate"]["needs"] if "if" not in jobs[name]}
    assert unconditional == {"changes", "docs-unit"}


def _concurrency_group(doc, event_name, run_id, pr_number=None):
    """Expand dotted context names and || fallbacks in the group template."""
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


def test_gate_runs_the_gate_script_with_needs_json(jobs):
    steps = jobs["gate"]["steps"]
    text = yaml.safe_dump(steps)
    assert "script/ci/gate_result.py" in text
    assert "toJSON(needs)" in text


@pytest.mark.parametrize("job", sorted(set(SCOPED) - {"docs-unit"}))
def test_scoped_jobs_wait_for_changes_and_check_their_flag(jobs, job):
    cfg = jobs[job]
    needs = cfg["needs"] if isinstance(cfg["needs"], list) else [cfg["needs"]]
    assert "changes" in needs
    # Merge groups select every flag and have no pull_request payload.
    expected = f"needs.changes.outputs.{SCOPED[job]} == 'true'"
    if job in {
        *CORE_GPU_PARTS, "core-official-nativepython", "stream-smoke",
        "stream-visual-e2e", "headless-smoke", "gui-runtime",
    }:
        expected += (
            " && (github.event_name != 'pull_request' || "
            "github.event.pull_request.head.repo.full_name == github.repository)"
        )
    assert _condition(cfg) == expected


def test_docs_unit_always_runs_after_changes(jobs):
    cfg = jobs["docs-unit"]
    assert "if" not in cfg
    assert "changes" in (cfg["needs"] if isinstance(cfg["needs"], list) else [cfg["needs"]])


def test_stream_smoke_is_a_stream_group_job_that_waits_for_stream_unit(jobs):
    cfg = jobs["stream-smoke"]
    assert "stream-unit" in cfg["needs"]
    assert cfg["uses"] == "./.github/workflows/ci-stream-smoke.yaml"
    # Same fork guard as core-gpu: fork code never reaches the GPU host.
    assert "github.event.pull_request.head.repo.full_name == github.repository" in str(
        cfg["if"]
    )


@pytest.mark.parametrize("job", CORE_GPU_PARTS)
def test_gpu_job_waits_for_core_unit_and_keeps_the_fork_guard(jobs, job):
    cfg = jobs[job]
    assert sorted(cfg["needs"]) == ["changes", "core-unit"]
    assert "github.event.pull_request.head.repo.full_name == github.repository" in str(
        cfg["if"]
    )


def test_build_receives_the_selected_stages_and_bats_skip(jobs):
    cfg = jobs["core-build"]
    assert cfg["with"]["extra_stages"] == "${{ needs.changes.outputs.stages }}"
    assert "BATS_SKIP_GROUPS=${{ needs.changes.outputs.bats_skip }}" in cfg["with"][
        "build_args"
    ]


def test_core_build_disables_gha_buildx_cache(jobs):
    assert jobs["core-build"]["with"]["disable_cache"] is True


def test_release_waits_for_gate_and_only_runs_on_tags(jobs):
    cfg = jobs["release"]
    needs = cfg["needs"] if isinstance(cfg["needs"], list) else [cfg["needs"]]
    assert "gate" in needs
    assert _condition(cfg) == "startsWith(github.ref, 'refs/tags/')"


def test_changes_job_exposes_every_flag_the_jobs_read(jobs):
    outputs = jobs["changes"]["outputs"]
    for key in ("groups", "core", "gui", "stream", "headless", "docs", "build",
                "stages", "bats_skip"):
        assert key in outputs, key
