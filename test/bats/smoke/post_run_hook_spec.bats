#!/usr/bin/env bats
# bats file_tags=stream

bats_require_minimum_version 1.5.0

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
  HOOK="${BATS_TEST_DIRNAME}/post_run_hook.sh"
  REPO="${BATS_TEST_TMPDIR}/repo"
  export FILE_PATH="${REPO}"
  export POST_RUN_DRYRUN=1
  unset OWV_IMAGE ISAAC_CONFIG
  PINNED_IMAGE="$(
    . "${BATS_TEST_DIRNAME}/owv_image.sh"
    echo "${OWV_IMAGE}"
  )"
  unset PROJECT_NAME
  mkdir -p "${REPO}/script"
  cp "${BATS_TEST_DIRNAME}/owv_image.sh" "${REPO}/script/"
  cp -r "${SETUP_TEST_ROOT}/framework" "${SETUP_TEST_ROOT}/config" "${REPO}"
  cp -r "${SETUP_TEST_ROOT}/script/local" "${REPO}/script/"
  printf '[stream]\npublic_ip="localhost"\n' > "${REPO}/config/config.local.toml"
  printf 'USER_NAME=alice\nIMAGE_NAME=isaac\nDOCKER_HUB_USER=alice\n' \
    > "${REPO}/.env.generated"
}

@test "post-run: non-stream target is a no-op" {
  run --separate-stderr "${HOOK}" -t headless -d
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
}

@test "post-run: stream without -d is a no-op" {
  run --separate-stderr "${HOOK}" -t stream
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
}

@test "post-run: stream + -d is a no-op with ISAAC_SKIP_STREAM_POST_RUN=1" {
  ISAAC_SKIP_STREAM_POST_RUN=1 run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  [ -z "${output}" ]
  [ -z "${stderr}" ]
}

@test "post-run: stream + -d starts the viewer in stream-only mode" {
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  [[ "${output}" == *"docker run "* ]]
  [[ "${output}" == *" -e VIEWER_UI_MODE=stream-only "* ]]
  [[ "${output}" != *VIEWER_AUTO_LAUNCH* ]]
}

@test "post-run: all shared settings reach the viewer environment" {
  printf '[stream]\npublic_ip="robot.local"\nsignal_port=49200\nmedia_port=48000\nserve_port=5273\n' > "${REPO}/lab.toml"
  printf '[environment]\nenv_1="ISAAC_CONFIG=lab.toml"\n' > "${REPO}/setup.local.toml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  for setting in SIGNALING_SERVER=robot.local SIGNALING_PORT=49200 MEDIA_PORT=48000 SERVE_PORT=5273; do
    [[ "${output}" == *" -e ${setting} "* ]]
  done
  [[ "${output}" != *"/etc/host.yaml"* ]]
}

@test "post-run: legacy host.yaml stops viewer startup with migration instructions" {
  touch "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -ne 0 ]
  [[ "${stderr}" == *config/config.local.toml* ]]
  [ -z "${output}" ]
}

@test "post-run: viewer container name derives from IMAGE_NAME (per-stack)" {
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker rm -f alice-isaac-owv'
  echo "${output}" | grep -qE 'docker run .*--name alice-isaac-owv'
  ! echo "${output}" | grep -qE 'owv-'
}

@test "post-run: .env overlays the generated viewer identity" {
  printf 'USER_NAME=bob\n' > "${REPO}/.env"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  [[ "${output}" == *"--name bob-isaac-owv "* ]]
}

@test "post-run: dry-run plans the pinned published viewer image (#121, #284)" {
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  grep -Fxq "docker pull ${PINNED_IMAGE}" <<< "${output}"
  [ "$(awk '/^docker run / {print $NF}' <<< "${output}")" = "${PINNED_IMAGE}" ]
  run grep -E 'owv:runtime|omniverse_web_viewer:(runtime|latest)' <<< "${output}"
  [ "$status" -eq 1 ]
}

run_with_docker_stub() {
  unset POST_RUN_DRYRUN
  export INSPECT_STATUS="$1"
  export DOCKER_LOG="${REPO}/docker.log"
  mkdir -p "${REPO}/bin"
  cat > "${REPO}/bin/docker" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "${DOCKER_LOG}"
if [[ "$1" == logs ]]; then echo "Accepting connections at http://localhost:5173"; fi
if [[ "$1" == image && "$2" == inspect ]]; then
  exit "${INSPECT_STATUS}"
fi
STUB
  chmod +x "${REPO}/bin/docker"
  export PATH="${REPO}/bin:${PATH}"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
}

@test "post-run: a viewer that never reports its port fails without stopping the container" {
  export DOCKER_LOG="${REPO}/docker.log"
  mkdir -p "${REPO}/bin"
  cat > "${REPO}/bin/docker" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "${DOCKER_LOG}"
if [[ "$1" == logs ]]; then echo "Accepting connections at http://localhost:9"; fi
exit 0
STUB
  chmod +x "${REPO}/bin/docker"
  export PATH="${REPO}/bin:${PATH}"
  export POST_RUN_DRYRUN=0
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -ne 0 ]
  grep -q '^run ' "${DOCKER_LOG}"
  ! grep -qE '^(stop|kill) ' "${DOCKER_LOG}"
}

assert_viewer_calls() {
  diff -u <(printf '%s\n' "$@") <(awk '
    $1 == "image" && $2 == "inspect" || $1 == "pull" {print}
    $1 == "run" {print "run", $NF}
  ' "${DOCKER_LOG}")
}

@test "post-run: a missing viewer image is pulled before it runs (#284)" {
  run_with_docker_stub 1
  assert_viewer_calls "image inspect ${PINNED_IMAGE}" "pull ${PINNED_IMAGE}" "run ${PINNED_IMAGE}"
}

@test "post-run: a locally present viewer image runs without a pull (#284)" {
  run_with_docker_stub 0
  assert_viewer_calls "image inspect ${PINNED_IMAGE}" "run ${PINNED_IMAGE}"
}

@test "post-run: OWV_IMAGE overrides the image inspected, pulled and run (#284)" {
  export OWV_IMAGE="ghcr.io/ycpss91255-lab/omniverse_web_viewer:9.9.9"
  run_with_docker_stub 1
  assert_viewer_calls "image inspect ${OWV_IMAGE}" "pull ${OWV_IMAGE}" "run ${OWV_IMAGE}"
}

@test "post-run: the viewer carries the Compose project label so a job reap filter selects it (isaac#812)" {
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker run .*--label com\.docker\.compose\.project=alice-isaac '
}

@test "post-run: a distinct PROJECT_NAME is the viewer's Compose project label (isaac#812)" {
  printf 'USER_NAME=alice\nIMAGE_NAME=isaac\nDOCKER_HUB_USER=alice\nPROJECT_NAME=isaac-smoke-7-1\n' \
    > "${REPO}/.env.generated"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker run .*--label com\.docker\.compose\.project=isaac-smoke-7-1 '
}
