#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${repo_root}"
# shellcheck source=gpu_job_lib.sh
. "${repo_root}/script/ci/gpu_job_lib.sh"

gpu_job_apply_and_pin_ws_path
gpu_job_build headless
gpu_job_cache_dirs

gpu_job_group "Headless smoke (stage boots, stays running, RestartCount 0)"
SMOKE_PROJECT="isaac-hl-smoke-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}" \
  bash script/ci/headless_smoke.sh
gpu_job_endgroup
