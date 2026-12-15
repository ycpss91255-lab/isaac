import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from gpu_pin import GPU_JOBS

pytestmark = pytest.mark.core

_SCRIPT = Path(__file__).resolve().parents[3] / "script" / "ci" / "gate_result.py"
_HOSTED_JOBS = (
    "docs-unit", "docs-readme-dev-commands", "docs-base-commands", "core-unit",
    "gui-unit", "stream-unit", "core-build", "headless-unit",
)
_HOSTED_ONLY_EVENTS = ("pull_request", "merge_group")


@pytest.fixture(scope="module")
def gate():
    spec = importlib.util.spec_from_file_location("gate_result", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["gate_result"] = module
    spec.loader.exec_module(module)
    return module


def _needs(**results):
    return {name: {"result": result, "outputs": {}} for name, result in results.items()}


def test_all_success_passes(gate):
    ok, _ = gate.evaluate(_needs(changes="success", **{"core-unit": "success"}))
    assert ok


def test_skipped_jobs_pass(gate):
    ok, _ = gate.evaluate(
        _needs(changes="success", **{"core-gpu": "skipped", "stream-unit": "skipped"})
    )
    assert ok


def test_gate_job_sets_match_workflow_policy(gate):
    assert "core-gpu-perf" in GPU_JOBS
    assert gate._GPU_JOBS == GPU_JOBS
    assert gate._RELEASE_JOBS == {"changes", *_HOSTED_JOBS, *GPU_JOBS}


def test_docs_only_pr_passes_with_all_gpu_jobs_skipped(gate):
    results = dict.fromkeys((*_HOSTED_JOBS, *GPU_JOBS), "skipped")
    results["docs-unit"] = "success"
    ok, lines = gate.evaluate(_needs(changes="success", **results), event="pull_request")
    assert ok, lines


@pytest.mark.parametrize("event", _HOSTED_ONLY_EVENTS)
@pytest.mark.parametrize("gpu_result", ["skipped", None], ids=["skipped", "missing"])
def test_hosted_only_gate_reports_gpu_jobs_as_skipped_by_policy(gate, event, gpu_result):
    needs = _needs(changes="success", **dict.fromkeys(_HOSTED_JOBS, "success"))
    if gpu_result is not None:
        needs.update(_needs(**dict.fromkeys(GPU_JOBS, gpu_result)))
    ok, lines = gate.evaluate(needs, event=event)
    assert ok, lines
    policy_report = "\n".join(line for line in lines if "skipped-by-policy" in line)
    assert GPU_JOBS <= set(re.findall(r"[\w-]+", policy_report))


@pytest.mark.parametrize("event", _HOSTED_ONLY_EVENTS)
@pytest.mark.parametrize("bad", ["failure", "cancelled"])
@pytest.mark.parametrize("job", sorted(GPU_JOBS))
def test_explicit_gpu_failure_fails_hosted_only_gate(gate, event, job, bad):
    needs = _needs(changes="success", **dict.fromkeys(_HOSTED_JOBS, "success"))
    needs.update(_needs(**{job: bad}))
    ok, lines = gate.evaluate(needs, event=event)
    assert not ok
    assert any(job in line and bad in line and line.startswith("FAIL") for line in lines)


@pytest.mark.parametrize("event", _HOSTED_ONLY_EVENTS)
@pytest.mark.parametrize("job", _HOSTED_JOBS)
def test_hosted_failure_still_fails_hosted_only_gate(gate, event, job):
    ok, lines = gate.evaluate(_needs(changes="success", **{job: "failure"}), event=event)
    assert not ok
    assert any(job in line and "failure" in line for line in lines)


@pytest.mark.parametrize("event", _HOSTED_ONLY_EVENTS)
@pytest.mark.parametrize("result", ["failure", "skipped", None])
def test_hosted_only_gate_requires_successful_changes(gate, event, result):
    needs = _needs(**{"docs-unit": "success"})
    if result is not None:
        needs.update(_needs(changes=result))
    ok, lines = gate.evaluate(needs, event=event)
    assert not ok
    assert any("changes" in line for line in lines)


@pytest.mark.parametrize(("result", "expected"), [("failure", False), ("skipped", True)])
def test_push_judges_scoped_gpu_job(gate, result, expected):
    ok, lines = gate.evaluate(_needs(changes="success", **{"core-gpu": result}), event="push")
    assert ok == expected, lines
    assert any(
        "core-gpu" in line and result in line and "skipped-by-policy" not in line
        for line in lines
    )


@pytest.mark.parametrize("event", ["push", *_HOSTED_ONLY_EVENTS])
@pytest.mark.parametrize(("result", "expected"), [
    ("success", True), ("skipped", False), ("failure", False), (None, False),
])
def test_full_release_lane_requires_gpu_success_regardless_of_event(gate, event, result, expected):
    needs = _needs(changes="success", **dict.fromkeys((*_HOSTED_JOBS, *GPU_JOBS), "success"))
    needs["changes"]["outputs"]["release_lane"] = "full"
    job = "headless-readme-acceptance"
    if result is None:
        del needs[job]
    else:
        needs[job]["result"] = result
    ok, lines = gate.evaluate(needs, event=event)
    assert ok == expected, lines
    if not expected:
        assert any(job in line and (result or "missing") in line for line in lines)


@pytest.mark.parametrize("bad", ["failure", "cancelled"])
def test_a_failed_or_cancelled_job_fails(gate, bad):
    ok, lines = gate.evaluate(
        _needs(changes="success", **{"core-unit": "success", "core-gpu": bad})
    )
    assert not ok
    assert any("core-gpu" in line and bad in line for line in lines)


def test_changes_not_succeeding_fails_even_if_the_rest_is_skipped(gate):
    ok, lines = gate.evaluate(_needs(changes="failure", **{"core-gpu": "skipped"}))
    assert not ok
    assert any("changes" in line for line in lines)


def test_missing_changes_job_fails(gate):
    ok, _ = gate.evaluate(_needs(**{"core-unit": "success"}))
    assert not ok


def test_empty_needs_fails(gate):
    ok, _ = gate.evaluate({})
    assert not ok


def _cli(needs, event=None):
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
    env["NEEDS_JSON"] = json.dumps(needs)
    if event is not None:
        env["EVENT_NAME"] = event
    return subprocess.run(
        [sys.executable, str(_SCRIPT)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_cli_exit_codes():
    assert _cli(_needs(changes="success", **{"core-gpu": "skipped"})).returncode == 0
    assert _cli(_needs(changes="success", **{"core-gpu": "failure"})).returncode == 1


@pytest.mark.parametrize(("event", "expected_rc"), [
    ("pull_request", 1), ("merge_group", 1), ("push", 1), ("", 1),
])
def test_cli_uses_event_name_to_judge_a_failed_gpu_job(event, expected_rc):
    proc = _cli(_needs(changes="success", **{"core-unit": "success", "core-gpu": "failure"}), event)
    assert proc.returncode == expected_rc, proc.stdout


def test_cli_without_needs_json_exits_2():
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
    result = subprocess.run(
        [sys.executable, str(_SCRIPT)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode == 2


def test_main_identifies_failed_hosted_job(gate, monkeypatch, capsys):
    monkeypatch.setenv("NEEDS_JSON", json.dumps(_needs(changes="success", **{"core-unit": "cancelled"})))
    monkeypatch.setenv("EVENT_NAME", "pull_request")
    assert gate.main() == 1
    assert "FAIL core-unit: cancelled" in capsys.readouterr().out.splitlines()
