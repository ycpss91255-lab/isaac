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

# shellcheck source=/dev/null
. ./.env.generated

artifacts="${PWD}/artifacts/pythontests"
patch_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/patches" && pwd)"
test_image="${DOCKER_HUB_USER:?}/${IMAGE_NAME:?}:test"
camera_overlay=""
mkdir -p "${artifacts}"
status=0
declare -A bucket_limits=([asset]=900 [deprecated]=300 [core]=2700 [sensors]=4500)
for bucket in "$@"; do
  seconds=${BUCKET_TIMEOUT_SECONDS:-${bucket_limits[${bucket}]}}
  container="cc-${BASELINE_PROJECT:?}-${bucket}"
  report="${artifacts}/${bucket}.xml"
  container_report="/artifacts/${bucket}.xml"
  kit_output="$(mktemp -d "${artifacts}/${bucket}.XXXXXX")"
  chmod a+rwx "${kit_output}"
  script_args="--/exts/omni.kit.test/testExtOutputPath=/artifacts/kit-logs"
  runner=(/isaac-sim/run_tests.py)
  camera_mounts=()
  if [[ "${bucket}" == core ]]; then
    script_args+=" --/exts/omni.kit.test/testExtDefaultTimeout=600"
  elif [[ "${bucket}" == sensors ]]; then
    if [[ -z ${camera_overlay} ]]; then
      overlay_root="$(mktemp -d "${PWD}/artifacts/camera-overlay.XXXXXX")"
      trap 'rm -rf -- "${overlay_root}"' EXIT
      camera_overlay="${overlay_root}/tests"
      mkdir -m 777 "${camera_overlay}"
      camera_tests=/isaac-sim/extsDeprecated/isaacsim.sensors.camera/isaacsim/sensors/camera/tests
      if ! docker run --rm --name "${container}-patch" \
        -v "${patch_dir}/prepare_camera_tests.sh:/prepare-camera.sh:ro" \
        -v "${patch_dir}/camera-readiness.patch:/camera.patch:ro" \
        -v "${camera_overlay}:/patched" --entrypoint bash "${test_image}" \
        /prepare-camera.sh "${camera_tests}" /patched /camera.patch; then
        echo "Official camera patch failed. Check IsaacSim#966 before updating the image or patch." >&2
        exit 1
      fi
    fi
    for source in "${camera_overlay}"/*.py; do
      camera_mounts+=(-v "${source}:${camera_tests}/${source##*/}:ro")
    done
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
  : > "${report}"
  chmod a+rw "${report}"

  docker_status=0
  started=${SECONDS}
  timeout --foreground --signal=KILL "${seconds}s" docker run --rm --name "${container}" --gpus all \
    --label "com.docker.compose.project=${BASELINE_PROJECT:?}" \
    -e ACCEPT_EULA=Y -e PRIVACY_CONSENT=Y \
    --workdir /tmp \
    -v "${PWD}/isaac-sim/kit/cache:/isaac-sim/kit/cache" \
    -v "${report}:${container_report}" \
    -v "${kit_output}:/artifacts/kit-logs" \
    "${camera_mounts[@]}" --entrypoint python3 "${test_image}" \
    "${runner[@]}" --suite pythontests --bucket "${bucket}" \
    --output "${container_report}" --script-args="${script_args}" || docker_status=$?
  timeout_message=""
  if (( (docker_status == 124 || docker_status == 137) && SECONDS - started >= seconds )); then
    docker rm -f "${container}" || echo "${bucket}: failed to remove container ${container}" >&2
    timeout_message="${bucket}: timed out after ${seconds}s"
    echo "${timeout_message}" >&2
    status=1
  elif (( docker_status != 0 )); then
    echo "${bucket}: Docker exited with status ${docker_status}" >&2
    status=1
  fi

  python3 "${BASH_SOURCE[0]%/*}/check_official_pythontests.py" \
    "${bucket}" "${report}" "${kit_output}" "${timeout_message}" || status=1
done

exit "${status}"
