#!/usr/bin/env bash
set -euo pipefail

if (( $# == 0 )); then
  set -- asset deprecated core sensors
fi
for bucket in "$@"; do
  case "${bucket}" in
    asset|deprecated|core|sensors) ;;
    *)
      echo "Unknown pythontests bucket '${bucket}'." >&2
      exit 1
      ;;
  esac
done

# gpu_integration_job.sh runs from the checkout where setup wrote the image tag.
# shellcheck source=/dev/null
. ./.env.generated

artifacts="${PWD}/artifacts/pythontests"
mkdir -p "${artifacts}"
status=0
for bucket in "$@"; do
  report="${artifacts}/${bucket}.xml"
  container_report="/artifacts/${bucket}.xml"
  kit_output="$(mktemp -d "${artifacts}/${bucket}.XXXXXX")"
  chmod a+rwx "${kit_output}"
  script_args="--/exts/omni.kit.test/testExtOutputPath=/artifacts/kit-logs"
  runner=(/isaac-sim/run_tests.py)
  if [[ "${bucket}" == core ]]; then
    # Cold shader compilation can exhaust Kit's default 300 seconds in core.utils.
    # This setting preserves any explicit timeout in an extension's test config.
    script_args+=" --/exts/omni.kit.test/testExtDefaultTimeout=600"
  elif [[ "${bucket}" == sensors ]]; then
    # run_tests.py shares script_args across the bucket. Append the override
    # only to the RTX launcher, after its two upstream excludes.
    # This wrapper relies on the official /isaac-sim/run_tests.py launching each
    # bucket launcher via subprocess.run([script] + DEFAULT_SCRIPT_ARGS + shlex.split(script_args))
    # and on each tests-*.sh forwarding "$@". Re-verify both when upgrading Isaac Sim.
    kit='--/exts/omni.kit.test'
    tiled_case='isaacsim.sensors.experimental.rtx.tests.test_tiled_camera_sensor.TestTiledCameraSensor.test_tiled_data'
    runner=(-c '
import os, runpy, subprocess, sys

_, override, script, *args = sys.argv
run = subprocess.run
def run_launcher(command, **kwargs):
    if os.path.basename(command[0]) == "tests-isaacsim.sensors.experimental.rtx.sh":
        command = [*command, override]
    return run(command, **kwargs)

subprocess.run = run_launcher
sys.argv = [script, *args]
sys.path[0] = os.path.dirname(script)
runpy.run_path(script, run_name="__main__")
' "${kit}/testExtArgs/2=${kit}/excludeTests/2='${tiled_case}'" "${runner[@]}")
  fi
  # Bind a fresh writable file for the image's non-root user on rootless Docker.
  # Keep the bind outside sticky /tmp so another UID can open it for writing.
  : > "${report}"
  chmod a+rw "${report}"

  # The asset scripts write relative to their working directory.
  docker_status=0
  docker run --rm --name "cc-${BASELINE_PROJECT:?}-${bucket}" --gpus all \
    --label "com.docker.compose.project=${BASELINE_PROJECT:?}" \
    -e ACCEPT_EULA=Y -e PRIVACY_CONSENT=Y \
    --workdir /tmp \
    -v "${PWD}/isaac-sim/kit/cache:/isaac-sim/kit/cache" \
    -v "${report}:${container_report}" \
    -v "${kit_output}:/artifacts/kit-logs" \
    --entrypoint python3 "${DOCKER_HUB_USER:?}/${IMAGE_NAME:?}:test" \
    "${runner[@]}" --suite pythontests --bucket "${bucket}" \
    --output "${container_report}" --script-args="${script_args}" || docker_status=$?
  if (( docker_status != 0 )); then
    echo "${bucket}: Docker exited with status ${docker_status}" >&2
    status=1
  fi

  # The upstream runner can exit zero for a failure. Always check the report
  # and continue through the remaining buckets so both results are available.
  python3 "${BASH_SOURCE[0]%/*}/check_official_pythontests.py" \
    "${bucket}" "${report}" "${kit_output}" || status=1
done

exit "${status}"
