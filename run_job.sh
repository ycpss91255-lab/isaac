#!/usr/bin/env bash
# usage: run_job.sh BASE JOB   -- fresh clone, run the CI script exactly as the workflow does
BASE=$1; JOB=$2; SHA=a9ae3d43c1a4bf7a8a90763aa875e1d78b5ede7e
W=$BASE/$JOB; TAG=cc818$JOB
mkdir -p "$BASE/logs" "$BASE/rc"
git clone -q <isaac repo> "$W" && git -C "$W" checkout -q $SHA || exit 99
cd "$W"
export GITHUB_WORKSPACE=$W GITHUB_RUN_ID=$TAG GITHUB_RUN_ATTEMPT=1 RUNNER_TEMP=$BASE/tmp-$JOB
export ISAAC_CI_CACHE_ROOT=$BASE/cache-$JOB GITHUB_REF=refs/heads/main GITHUB_EVENT_NAME=push CI=true
mkdir -p "$RUNNER_TEMP" "$ISAAC_CI_CACHE_ROOT"
echo "start $(date +%s) $(date -Is)" > "$BASE/rc/$JOB.times"
case $JOB in
 headless-smoke) cmd=(script/ci/headless_smoke_job.sh);;
 stream-smoke) cmd=(script/ci/stream_smoke_job.sh);;
 stream-visual-e2e) cmd=(script/ci/stream_visual_e2e_job.sh);;
 gui-runtime) cmd=(script/ci/gui_runtime.sh);;
 core-gpu) export ISAAC_GPU_PART=pytest; cmd=(script/ci/gpu_integration_job.sh);;
 startuptests) export ISAAC_GPU_PART=startuptests; cmd=(script/ci/gpu_integration_job.sh);;
 pythontests-asset|pythontests-core|pythontests-sensors) export ISAAC_GPU_PART=$JOB; cmd=(script/ci/gpu_integration_job.sh);;
 nativepython) cmd=(script/ci/official_nativepython_job.sh);;
esac
timeout 14400 "${cmd[@]}" > "$BASE/logs/$JOB.log" 2>&1; rc=$?
echo "end $(date +%s) rc=$rc" >> "$BASE/rc/$JOB.times"
echo $rc > "$BASE/rc/$JOB.rc"
