"""檢查 GPU 作業的顯存標籤，以及重跑時的 Compose 專案與容器清理範圍。"""

import json
import pathlib
import re

import yaml

import pytest

from gpu_pin import GPU_REUSABLE_PATH

pytestmark = pytest.mark.core

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_WORKFLOWS = _ROOT / ".github" / "workflows"
_EXPECTED_CALLERS = {
    ("main.yaml", "core-gpu"),
    ("main.yaml", "gui-runtime"),
    ("main.yaml", "core-gpu-startuptests"),
    ("main.yaml", "core-gpu-pythontests-asset"),
    ("main.yaml", "core-gpu-pythontests-core"),
    ("main.yaml", "core-gpu-pythontests-sensors"),
    ("ci-stream-smoke.yaml", "stream-smoke"),
    ("ci-stream-visual-e2e.yaml", "stream-visual-e2e"),
    ("ci-headless-smoke.yaml", "headless-smoke"),
    ("ci-official-native-python.yaml", "core-official-nativepython"),
}


def _gpu_callers():
    callers = {}
    for path in sorted(_WORKFLOWS.glob("*.y*ml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name, job in workflow.get("jobs", {}).items():
            if job.get("uses", "").startswith(GPU_REUSABLE_PATH + "@"):
                callers[path.name, name] = job
    return callers


_CALLERS = _gpu_callers()
_caller_cases = pytest.mark.parametrize(
    "caller", _CALLERS, ids=["/".join(key) for key in _CALLERS]
)


def test_gpu_caller_cases_cover_expected_jobs():
    assert set(_CALLERS) == _EXPECTED_CALLERS


def _comment_above_runner_labels(filename, job_name):
    """依 YAML 鍵的位置取得註解，避免誤用同一檔案中其他作業的理由。"""
    source = (_WORKFLOWS / filename).read_text(encoding="utf-8")
    node = yaml.compose(source)
    for field in ("jobs", job_name, "with", "runner-labels"):
        key, node = next((key, value) for key, value in node.value if key.value == field)
    return source.splitlines()[key.start_mark.line - 1].strip()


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
    assert re.fullmatch(r"vram-gb-(1|2|4|8|16|32|all)", vram[0])
    if vram[0] == "vram-gb-all":
        comment = _comment_above_runner_labels(*caller)
        assert re.fullmatch(r"# vram-gb-all:\s*\S.*", comment), (
            "explain the whole-GPU reservation directly above runner-labels"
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
