import importlib.util
import sys
from pathlib import Path

import pytest
import yaml
from gpu_pin import GPU_EVENT_GUARD

pytestmark = pytest.mark.headless

_ROOT = Path(__file__).resolve().parents[3]
_WORKFLOWS = _ROOT / ".github" / "workflows"


def _load(name):
    return yaml.safe_load((_WORKFLOWS / name).read_text())


def _triggers(doc):
    return doc.get("on", doc.get(True))


def test_the_smoke_workflow_runs_the_job_script_on_the_gpu_runner():
    job = _load("ci-headless-smoke.yaml")["jobs"]["headless-smoke"]
    assert job["uses"].startswith(
        "ycpss91255-lab/.github/.github/workflows/gpu-self-hosted.yml@"
    )
    assert job["with"]["run-script"] == "./script/ci/headless_smoke_job.sh"


def test_the_smoke_workflow_is_callable_and_manually_dispatchable():
    triggers = _triggers(_load("ci-headless-smoke.yaml"))
    assert "workflow_call" in triggers
    assert "workflow_dispatch" in triggers
    assert "schedule" not in triggers


def test_main_runs_the_scoped_headless_smoke_outside_pr_and_merge_group():
    cfg = _load("main.yaml")["jobs"]["headless-smoke"]
    assert cfg["uses"] == "./.github/workflows/ci-headless-smoke.yaml"
    assert " ".join(cfg["if"].split()) == (
        f"needs.changes.outputs.headless == 'true' && {GPU_EVENT_GUARD}"
    )


def test_the_gate_waits_for_the_smoke():
    assert "headless-smoke" in _load("main.yaml")["jobs"]["gate"]["needs"]


def test_the_scripts_are_baked_into_the_image_for_the_bats_spec():
    dockerfile = (_ROOT / "Dockerfile").read_text()
    assert "script/ci/headless_smoke.sh" in dockerfile
    assert "script/ci/headless_smoke_job.sh" in dockerfile


def test_a_change_to_the_smoke_selects_the_headless_group():
    spec = importlib.util.spec_from_file_location(
        "changed_groups", _ROOT / "script" / "ci" / "changed_groups.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("changed_groups", module)
    spec.loader.exec_module(module)
    for path in (
        "script/ci/headless_smoke.sh",
        "script/ci/headless_smoke_job.sh",
        ".github/workflows/ci-headless-smoke.yaml",
    ):
        assert "headless" in module.classify(path), path


def test_full_release_gate_requires_readme_runtime_acceptance():
    jobs = _load("main.yaml")["jobs"]
    acceptance = jobs.get("headless-readme-acceptance")
    assert acceptance is not None, "RC CI must exercise the README from an extracted release archive"
    assert "headless-readme-acceptance" in jobs["gate"]["needs"]
    assert " ".join(acceptance["if"].split()) == (
        "needs.changes.outputs.release_lane == 'full' || "
        f"({GPU_EVENT_GUARD} && needs.changes.outputs.headless == 'true')"
    )


def test_readme_acceptance_applies_the_documented_omnihub_setting():
    command = 'just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"'
    assert f"`{command}`" in (_ROOT / "README.md").read_text()
    source = (_ROOT / "script/ci/headless_readme_acceptance.sh").read_text()
    mount = 'bash script/ci/readme_mount_models.sh "$fixture"'
    after_apply = source.split(f"{mount}\n{command}\njust docker setup apply\n", 1)[1]
    before_run = after_apply.split("just docker run", 1)[0]
    config = 'docker compose --env-file .env.generated --profile headless config --format json > "$compose"'
    check = """jq -e '.services.headless.environment.OMNICLIENT_HUB_MODE == "disabled"'"""
    assert f'{config}\n{check} "$compose"' in before_run

    assert 'search_path = ["%s"]' in source
    assert 'env ISAAC_CONFIG="$runtime"' in source
    assert 'resolve_model_path("sample rig.usda", REPO_ROOT)' in source
    assert '"$artifacts/mounted.log" "$mounted_usd" --mounted --values' in source
