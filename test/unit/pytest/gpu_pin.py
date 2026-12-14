import re

import yaml

GPU_REUSABLE_TAG = "v0.4.0"
GPU_REUSABLE_MIN_TAG = "v0.4.0"
GPU_REUSABLE_PATH = "ycpss91255-lab/.github/.github/workflows/gpu-self-hosted.yml"
GPU_REUSABLE = f"{GPU_REUSABLE_PATH}@{GPU_REUSABLE_TAG}"
GPU_CALLER_FILES = {
    "main.yaml",
    "ci-stream-smoke.yaml",
    "ci-stream-visual-e2e.yaml",
    "ci-headless-smoke.yaml",
    "ci-official-native-python.yaml",
}


CORE_GPU_PARTS = {
    "core-gpu": "pytest",
    "core-gpu-perf": "perf",
    "core-gpu-startuptests": "startuptests",
    "core-gpu-pythontests-asset": "pythontests-asset",
    "core-gpu-pythontests-core": "pythontests-core",
    "core-gpu-pythontests-sensors": "pythontests-sensors",
}

GPU_JOBS = {
    *CORE_GPU_PARTS, "gui-runtime", "core-official-nativepython", "stream-smoke",
    "stream-visual-e2e", "stream-readme-acceptance", "headless-smoke",
    "headless-readme-acceptance", "headless-just-commands", "gui-readme-acceptance",
}
GPU_EVENT_GUARD = "github.event_name != 'pull_request' && github.event_name != 'merge_group'"


def gpu_reusable_jobs(workflows):
    for path in sorted(workflows.glob("*.y*ml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for name, job in workflow.get("jobs", {}).items():
            if job.get("uses", "").partition("@")[0] == GPU_REUSABLE_PATH:
                yield path.name, name, job


def tag_at_least_min(tag: str) -> bool:
    component = r"(0|[1-9][0-9]*)"
    match = re.fullmatch(rf"v{component}\.{component}\.{component}", tag)
    if match is None:
        return False
    version = tuple(map(int, match.groups()))
    minimum = tuple(map(int, GPU_REUSABLE_MIN_TAG[1:].split(".")))
    return version >= minimum
