#!/usr/bin/env bats
# bats file_tags=core
#
# Guard: every reusable-workflow reference to the org's gpu-self-hosted.yml
# must use a release tag at or above GPU_REUSABLE_MIN_TAG.
# test_workflow_pins.py is the authoritative structural guard for these pins.
#
# Motivation: when .github's main branch is broken even briefly, every isaac
# push/PR that reaches core-gpu or stream-smoke fails with "workflow
# file issue" and 0 jobs (run 42776185240, 2026-11-10).  Pinning to a release
# tag insulates callers from upstream breakage.  Dependabot (github-actions
# ecosystem, weekly) creates bump PRs when a new tag is cut, so we still
# advance -- just deliberately.
#
# The base build-worker.yaml and release-worker.yaml references are already
# pinned to the base subtree version. This spec covers gpu-self-hosted.yml.

bats_require_minimum_version 1.5.0

setup() {
  # Repo checkout: test/bats/smoke/ -> repo root.  devel-test image: the
  # Dockerfile bakes .github/workflows/ next to the specs (isaac#402).
  if [ -d "${BATS_TEST_DIRNAME}/../../../.github/workflows" ]; then
    WORKFLOW_DIR="${BATS_TEST_DIRNAME}/../../../.github/workflows"
    export PYTHONPATH="${BATS_TEST_DIRNAME}/../../../test/unit/pytest"
  else
    WORKFLOW_DIR="${BATS_TEST_DIRNAME}/workflows"
    export PYTHONPATH="${BATS_TEST_DIRNAME}"
  fi
  # A missing directory must fail, never pass vacuously.
  [ -d "${WORKFLOW_DIR}" ]
  py="$(_yaml_python)"
}

@test "all expected workflow files call the shared GPU workflow" {
  "${py}" - "${WORKFLOW_DIR}" <<'PY'
import sys
from pathlib import Path
from gpu_pin import GPU_CALLER_FILES, gpu_reusable_jobs

callers = {file for file, _, _ in gpu_reusable_jobs(Path(sys.argv[1]))}
assert callers == GPU_CALLER_FILES, callers ^ GPU_CALLER_FILES
PY
}

@test "every GPU workflow caller uses the supported release pin" {
  "${py}" - "${WORKFLOW_DIR}" <<'PY'
import sys
from pathlib import Path
from gpu_pin import GPU_REUSABLE, GPU_REUSABLE_TAG, gpu_reusable_jobs, tag_at_least_min

assert tag_at_least_min(GPU_REUSABLE_TAG), GPU_REUSABLE_TAG
for file, name, job in gpu_reusable_jobs(Path(sys.argv[1])):
    assert job["uses"] == GPU_REUSABLE, (file, name, job["uses"])
PY
}

_yaml_python() {
  local py
  for py in /isaac-sim/python.sh python3; do
    if "${py}" -c 'import yaml' >/dev/null 2>&1; then
      echo "${py}"
      return 0
    fi
  done
  return 1
}

# The five core GPU jobs of main.yaml (job id -> ISAAC_GPU_PART, isaac#626).
CORE_GPU_JOBS=(
  "core-gpu:pytest"
  "core-gpu-startuptests:startuptests"
  "core-gpu-pythontests-asset:pythontests-asset"
  "core-gpu-pythontests-core:pythontests-core"
  "core-gpu-pythontests-sensors:pythontests-sensors"
)

# Print one field of a core GPU job in main.yaml.
_gpu_reap_filter() {
  "${py}" -c '
import sys, yaml
from gpu_pin import GPU_REUSABLE
job = yaml.safe_load(open(sys.argv[1]))["jobs"][sys.argv[2]]
assert job["uses"] == GPU_REUSABLE, job["uses"]
print(job["with"]["reap-container-filter"])
' "${WORKFLOW_DIR}/main.yaml" "$1"
}

@test "every core GPU job passes its part-specific run-scoped reap-container-filter" {
  local entry job part
  for entry in "${CORE_GPU_JOBS[@]}"; do
    job="${entry%%:*}"
    part="${entry#*:}"
    run _gpu_reap_filter "${job}"
    [ "${status}" -eq 0 ]
    [ "${output}" = 'label=com.docker.compose.project=isaac-baseline-${{ github.run_id }}-${{ github.run_attempt }}-'"${part}" ]
  done
}

@test "each core GPU reap-container-filter names the BASELINE_PROJECT its part runs" {
  local src fake entry job part project rendered
  if [ -f "${BATS_TEST_DIRNAME}/gpu_integration_job.sh" ]; then
    src="${BATS_TEST_DIRNAME}"
  else
    src="${BATS_TEST_DIRNAME}/../../../script/ci"
  fi
  for entry in "${CORE_GPU_JOBS[@]}"; do
    job="${entry%%:*}"
    part="${entry#*:}"
    fake="$(mktemp -d)"
    mkdir -p "${fake}/script/ci" "${fake}/test"
    cp "${src}/gpu_job_lib.sh" "${src}/gpu_integration_job.sh" "${fake}/script/ci/"
    printf '#!/usr/bin/env bash\nprintf "WS_PATH=/x\\n" > .env.generated\n' > "${fake}/script/setup.sh"
    printf '#!/usr/bin/env bash\nexit 0\n' > "${fake}/script/build.sh"
    cp "${fake}/script/build.sh" "${fake}/script/ci/uid_matrix.sh"
    # Every workload stub records the project it was given.
    printf '#!/usr/bin/env bash\necho "${BASELINE_PROJECT}" > "${OBSERVED}"\n' \
      > "${fake}/test/assert_pytest_baseline.sh"
    cp "${fake}/test/assert_pytest_baseline.sh" "${fake}/script/ci/official_startuptests.sh"
    cp "${fake}/test/assert_pytest_baseline.sh" "${fake}/script/ci/official_pythontests.sh"
    chmod +x "${fake}"/script/*.sh "${fake}"/script/ci/*.sh "${fake}"/test/*.sh

    ISAAC_GPU_PART="${part}" ISAAC_CI_CACHE_ROOT="${fake}/ci-cache" GITHUB_WORKSPACE="${fake}" \
      GITHUB_RUN_ID=111 GITHUB_RUN_ATTEMPT=2 OBSERVED="${fake}/observed.txt" \
      bash "${fake}/script/ci/gpu_integration_job.sh" >/dev/null
    project="$(cat "${fake}/observed.txt")"
    [ -n "${project}" ]

    run _gpu_reap_filter "${job}"
    [ "${status}" -eq 0 ]
    rendered="${output}"
    rendered="${rendered//'${{ github.run_id }}'/111}"
    rendered="${rendered//'${{ github.run_attempt }}'/2}"
    [ "${rendered}" = "label=com.docker.compose.project=${project}" ]
    rm -rf "${fake}"
  done
}
