#!/usr/bin/env bash
set -euo pipefail

# gpu_integration_job.sh runs from the checkout where setup wrote the image tag.
# shellcheck source=/dev/null
. ./.env.generated

artifacts="${PWD}/artifacts/pythontests"
mkdir -p "${artifacts}"
status=0
# Successful runs took up to ~764s for asset and ~14s for deprecated (#440),
# and ~1720s for core (#438); limits are about 1.5x (asset 1.2x, deprecated 20x for cold start).
# Sensors took ~3600s under high load (#611), so allow 1.5x that time.
# The four limits total 155 minutes, within the 170-minute CI step.
declare -A bucket_limits=([asset]=900 [deprecated]=300 [core]=2700 [sensors]=5400)
buckets=(asset deprecated core sensors)
parallel=${PYTHONTESTS_PARALLEL:-0}

run_bucket() {
  local bucket=$1 seconds container report container_report kit_output script_args tiled_case
  local docker_status started timeout_message cache="${PWD}/isaac-sim/kit/cache"
  if [[ ${parallel} == 1 ]]; then
    cache+=".${bucket}"
    mkdir -p "${cache}"
    chmod a+rwx "${cache}"
  fi
  seconds=${BUCKET_TIMEOUT_SECONDS:-${bucket_limits[${bucket}]}}
  container="cc-${BASELINE_PROJECT:?}-${bucket}"
  report="${artifacts}/${bucket}.xml"
  container_report="/artifacts/${bucket}.xml"
  kit_output="$(mktemp -d "${artifacts}/${bucket}.XXXXXX")"
  chmod a+rwx "${kit_output}"
  script_args="--/exts/omni.kit.test/testExtOutputPath=/artifacts/kit-logs"
  if [[ "${bucket}" == core ]]; then
    # Cold shader compilation can exhaust Kit's default 300 seconds in core.utils.
    # This setting preserves any explicit timeout in an extension's test config.
    script_args+=" --/exts/omni.kit.test/testExtDefaultTimeout=600"
  elif [[ "${bucket}" == sensors ]]; then
    # Keep the RTX extension's two upstream excludes at indices 0 and 1.
    tiled_case='isaacsim.sensors.experimental.rtx.tests.test_tiled_camera_sensor.TestTiledCameraSensor.test_tiled_data'
    script_args+=" \"--/exts/omni.kit.test/testExtArgs/2=--/exts/omni.kit.test/excludeTests/2='${tiled_case}'\""
  fi
  # Bind a fresh writable file for the image's non-root user on rootless Docker.
  # Keep the bind outside sticky /tmp so another UID can open it for writing.
  : > "${report}"
  chmod a+rw "${report}"

  # The asset scripts write relative to their working directory.
  docker_status=0
  started=${SECONDS}
  timeout --foreground --signal=KILL "${seconds}s" docker run --rm --name "${container}" --gpus all \
    --label "com.docker.compose.project=${BASELINE_PROJECT:?}" \
    -e ACCEPT_EULA=Y -e PRIVACY_CONSENT=Y \
    --workdir /tmp \
    -v "${cache}:/isaac-sim/kit/cache" \
    -v "${report}:${container_report}" \
    -v "${kit_output}:/artifacts/kit-logs" \
    --entrypoint python3 "${DOCKER_HUB_USER:?}/${IMAGE_NAME:?}:test" \
    /isaac-sim/run_tests.py --suite pythontests --bucket "${bucket}" \
    --output "${container_report}" --script-args="${script_args}" || docker_status=$?
  timeout_message=""
  # timeout exits 124, or 137 when older coreutils report the KILL signal.
  if (( (docker_status == 124 || docker_status == 137) && SECONDS - started >= seconds )); then
    # The watchdog killed the Docker client. Remove the container and its Kit children.
    docker rm -f "${container}" || true
    timeout_message="${bucket}: timed out after ${seconds}s"
    echo "${timeout_message}" >&2
    status=1
  elif (( docker_status != 0 )); then
    echo "${bucket}: Docker exited with status ${docker_status}" >&2
    status=1
  fi

  # The upstream runner can exit zero for a failure. Always check the report
  # and continue through the remaining buckets so both results are available.
  python3 "${BASH_SOURCE[0]%/*}/check_official_pythontests.py" \
    "${bucket}" "${report}" "${kit_output}" "${timeout_message}" || status=1
}

if [[ ${parallel} == 1 ]]; then
  log_dir=$(mktemp -d)
  trap 'rm -rf -- "${log_dir}"' EXIT
  pids=()
  for bucket in "${buckets[@]}"; do
    (run_bucket "${bucket}"; exit "${status}") >"${log_dir}/${bucket}.log" 2>&1 &
    pids+=("$!")
  done
  for pid in "${pids[@]}"; do
    wait "${pid}" || status=1
  done
  for bucket in "${buckets[@]}"; do
    cat "${log_dir}/${bucket}.log"
  done
else
  for bucket in "${buckets[@]}"; do
    run_bucket "${bucket}"
  done
fi

exit "${status}"
