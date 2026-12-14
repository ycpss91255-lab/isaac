#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${repo_root}"
# shellcheck source=gpu_job_lib.sh
. "${repo_root}/script/ci/gpu_job_lib.sh"

part="${ISAAC_GPU_PART:-all}"
part_suffix="-${part}"
mark_expr=""
buckets=()
case "${part}" in
  all) part_suffix="" ;;
  pytest) mark_expr="not perf" ;;
  perf) mark_expr="perf" ;;
  startuptests) ;;
  pythontests-asset) buckets=(asset deprecated) ;;
  pythontests-core|pythontests-sensors) buckets=("${part#pythontests-}") ;;
  *)
    echo "Unknown ISAAC_GPU_PART '${part}'. Expected all, pytest, perf, startuptests, pythontests-asset, pythontests-core or pythontests-sensors." >&2
    exit 1
    ;;
esac

gpu_job_apply_and_pin_ws_path
gpu_job_build test
if [[ "${part}" == all || "${part}" == pytest ]]; then
  gpu_job_group "Check host UID and GID matrix with GPU import"
  script/ci/uid_matrix.sh
  gpu_job_endgroup
fi
gpu_job_cache_dirs "${part_suffix}"

export BASELINE_PROJECT="isaac-baseline-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}${part_suffix}"
if [[ "${part}" == all || "${part}" == pytest || "${part}" == perf ]]; then
  gpu_job_group "GPU integration pytest (${part})"
  GPU_PYTEST_MARK_EXPR="${mark_expr}" ./test/assert_pytest_baseline.sh --gpu
  gpu_job_endgroup
fi

if [[ "${part}" == all || "${part}" == startuptests ]]; then
  gpu_job_group "Official Isaac Sim startuptests"
  ./script/ci/official_startuptests.sh
  gpu_job_endgroup
fi

if [[ "${part}" == all || ${#buckets[@]} -gt 0 ]]; then
  gpu_job_group "Official Isaac Sim pythontests"
  ./script/ci/official_pythontests.sh "${buckets[@]}"
  gpu_job_endgroup
fi
