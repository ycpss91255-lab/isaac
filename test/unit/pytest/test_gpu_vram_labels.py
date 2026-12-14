import json
import pathlib
import re

import pytest
from gpu_pin import GPU_EVENT_GUARD, GPU_JOBS, gpu_reusable_jobs

pytestmark = pytest.mark.core

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_WORKFLOWS = _ROOT / ".github" / "workflows"
_EXPECTED_CALLERS = {
    ("main.yaml", "core-gpu"),
    ("main.yaml", "core-gpu-perf"),
    ("main.yaml", "gui-runtime"),
    ("main.yaml", "gui-readme-acceptance"),
    ("main.yaml", "headless-readme-acceptance"),
    ("main.yaml", "stream-readme-acceptance"),
    ("main.yaml", "headless-just-commands"),
    ("main.yaml", "core-gpu-startuptests"),
    ("main.yaml", "core-gpu-pythontests-asset"),
    ("main.yaml", "core-gpu-pythontests-core"),
    ("main.yaml", "core-gpu-pythontests-sensors"),
    ("ci-stream-smoke.yaml", "stream-smoke"),
    ("ci-stream-visual-e2e.yaml", "stream-visual-e2e"),
    ("ci-headless-smoke.yaml", "headless-smoke"),
    ("ci-official-native-python.yaml", "core-official-nativepython"),
}


# isaac#818: label = smallest runner-accepted tier >= ceil(measured peak x 1.25 / 1024) GiB.
# The runner (github_runner listener, ADR-0007) parses only 1/2/4/8/16/32/64/128/all, so an
# arbitrary N (e.g. 12) would be ignored and charged as a whole GPU.
# Peaks measured per container on RTX 5090 at a9ae3d43 (MiB): headless-smoke 0, stream-smoke 3434,
# stream-visual-e2e 3500, gui-runtime 2832, startuptests 2825,
# pythontests-asset 823, pythontests-core 6348, pythontests-sensors 9297, nativepython 9151.
_EXPECTED_VRAM = {
    # isaac#849: the clean exclusive pytest measurement peaked at 3651 MiB.
    ("main.yaml", "core-gpu"): "vram-gb-8",
    ("main.yaml", "core-gpu-perf"): "vram-gb-all",
    ("main.yaml", "gui-runtime"): "vram-gb-4",
    ("main.yaml", "gui-readme-acceptance"): "vram-gb-4",
    ("main.yaml", "core-gpu-startuptests"): "vram-gb-4",
    ("main.yaml", "core-gpu-pythontests-asset"): "vram-gb-2",
    ("main.yaml", "core-gpu-pythontests-core"): "vram-gb-8",
    ("main.yaml", "core-gpu-pythontests-sensors"): "vram-gb-16",
    # isaac#823: declared before measurement (headless scene with an RGB camera); re-measure per isaac#818.
    ("main.yaml", "headless-readme-acceptance"): "vram-gb-8",
    ("main.yaml", "stream-readme-acceptance"): "vram-gb-8",
    # isaac#834: use the README acceptance tier pending a peak measurement.
    ("main.yaml", "headless-just-commands"): "vram-gb-8",
    ("ci-stream-smoke.yaml", "stream-smoke"): "vram-gb-8",
    ("ci-stream-visual-e2e.yaml", "stream-visual-e2e"): "vram-gb-8",
    ("ci-headless-smoke.yaml", "headless-smoke"): "vram-gb-1",
    ("ci-official-native-python.yaml", "core-official-nativepython"): "vram-gb-16",
}


_CALLERS = {(file, job_id): job for file, job_id, job in gpu_reusable_jobs(_WORKFLOWS)}
_caller_cases = pytest.mark.parametrize(
    "caller", _CALLERS, ids=["/".join(key) for key in _CALLERS]
)


def test_gpu_caller_cases_cover_expected_jobs():
    assert set(_CALLERS) == _EXPECTED_CALLERS


@_caller_cases
def test_gpu_runner_labels(caller):
    raw = _CALLERS[caller].get("with", {}).get("runner-labels")
    assert isinstance(raw, str), "runner-labels must be a JSON array string"
    labels = json.loads(raw)
    assert isinstance(labels, list)
    assert all(isinstance(label, str) for label in labels)
    assert {"self-hosted", "gpu"} <= set(labels)

    vram = [label for label in labels if label.startswith("vram-gb-")]
    assert len(vram) == 1, f"expected exactly one VRAM label, found {vram!r}"
    assert re.fullmatch(r"vram-gb-(1|2|4|8|16|32|64|128|all)", vram[0])
    assert vram[0] == _EXPECTED_VRAM[caller]


def test_expected_vram_covers_expected_callers():
    assert set(_EXPECTED_VRAM) == _EXPECTED_CALLERS


def test_only_core_gpu_perf_reserves_the_whole_gpu():
    exclusive = {
        caller for caller, job in _CALLERS.items()
        if "vram-gb-all" in json.loads(job["with"]["runner-labels"])
    }
    assert exclusive == {("main.yaml", "core-gpu-perf")}


def test_core_gpu_perf_queues_after_every_other_gpu_job():
    perf = _CALLERS[("main.yaml", "core-gpu-perf")]
    assert set(perf["needs"]) == {"changes", "core-unit"} | (GPU_JOBS - {"core-gpu-perf"})
    assert " ".join(perf["if"].split()) == (
        "!cancelled() && needs.changes.outputs.core == 'true' && "
        "needs.core-unit.result == 'success' && !contains(needs.*.result, 'failure') && "
        + GPU_EVENT_GUARD
    )


@_caller_cases
def test_gpu_reap_filter_includes_run_and_attempt(caller):
    reap_filter = _CALLERS[caller].get("with", {}).get("reap-container-filter")
    assert isinstance(reap_filter, str) and reap_filter.strip()
    for field in ("run_id", "run_attempt"):
        assert re.search(rf"\$\{{\{{\s*github\.{field}\s*\}}\}}", reap_filter)


def test_compose_project_assignments_include_run_attempt():
    ci = _ROOT / "script" / "ci"
    checked = set()
    for path in [*sorted(ci.glob("*_job.sh")), ci / "stream_visual_e2e.sh"]:
        variables = (
            "project" if path.name == "stream_visual_e2e.sh" else "BASELINE_PROJECT|SMOKE_PROJECT"
        )
        assignment = re.compile(rf"""(?:^|\s)({variables})=("[^"]*"|'[^']*'|\S*)""")
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.lstrip().startswith("#"):
                continue
            for name, value in assignment.findall(line):
                assert not value.startswith("'") and re.search(
                    r"(?<!\\)\$(?:GITHUB_RUN_ATTEMPT\b|\{GITHUB_RUN_ATTEMPT\b)", value
                ), f"{path.name}: {name}={value} must expand GITHUB_RUN_ATTEMPT"
                checked.add(path.name)

    assert {
        "gpu_integration_job.sh",
        "headless_smoke_job.sh",
        "official_nativepython_job.sh",
        "stream_smoke_job.sh",
        "stream_visual_e2e.sh",
    } <= checked
