#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${repo_root}"
# shellcheck source=gpu_job_lib.sh
. "${repo_root}/script/ci/gpu_job_lib.sh"

gpu_job_apply_and_pin_ws_path
gpu_job_build stream
gpu_job_cache_dirs

gpu_job_group "Stream smoke (Isaac boots + a client streams + survives dwell)"
rc=0
SMOKE_PROJECT="isaac-smoke-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}" \
  SMOKE_REAP_PROJECT_PREFIX="isaac-smoke-" \
  bash script/ci/stream_smoke.sh || rc=$?
gpu_job_endgroup

if [ "${rc}" -ne 0 ]; then
  kit_log="isaac-sim/kit/logs/stream-smoke.log"
  if [ -f "${kit_log}" ]; then
    gpu_job_group "Full kit log (${kit_log})"
    cat "${kit_log}"
    gpu_job_endgroup
  fi
  exit "${rc}"
fi
