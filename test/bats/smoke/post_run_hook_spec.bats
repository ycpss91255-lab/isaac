#!/usr/bin/env bats
# bats file_tags=stream

bats_require_minimum_version 1.5.0

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
  HOOK="${BATS_TEST_DIRNAME}/post_run_hook.sh"
  REPO="$(mktemp -d)"
  export FILE_PATH="${REPO}"
  export POST_RUN_DRYRUN=1
  unset OWV_IMAGE ISAAC_PHYSICS_ENGINE
  PINNED_IMAGE="ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0"
  export HOST_YAML_LIB="${BATS_TEST_DIRNAME}/host_yaml.sh"
  unset PROJECT_NAME
  unset ISAAC_STREAM_CONTAINER
  mkdir -p "${REPO}/config"
  printf 'USER_NAME=alice\nIMAGE_NAME=isaac\nDOCKER_HUB_USER=alice\n' \
    > "${REPO}/.env.generated"
}

teardown() {
  rm -rf "${REPO}"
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

@test "post-run: stream + -d starts the viewer with stream-only UI mode" {
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker run .*-e VIEWER_UI_MODE=stream-only'
  ! echo "${output}" | grep -qE 'VIEWER_UI_MODE=usd-viewer'
  ! echo "${output}" | grep -qE 'VIEWER_AUTO_LAUNCH'
}

@test "post-run: omitted ports fall back to viewer defaults 49100/5173 (#231)" {
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker run .*-e SIGNALING_PORT=49100'
  echo "${output}" | grep -qE 'docker run .*-e SERVE_PORT=5173'
  ! echo "${output}" | grep -qE 'docker run .*-e MEDIA_PORT='
  ! echo "${output}" | grep -qE 'docker run .*--env-file'
}

@test "post-run: viewer signal/serve ports sourced from host.yaml (#231)" {
  printf 'network:\n  public_ip: "127.0.0.1"\nlivestream:\n  ports:\n    signal: 49200\n    serve: 5273\n' \
    > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker run .*-e SIGNALING_PORT=49200'
  echo "${output}" | grep -qE 'docker run .*-e SERVE_PORT=5273'
  ! echo "${output}" | grep -qE 'docker run .*-e SIGNALING_PORT=49100'
  ! echo "${output}" | grep -qE 'docker run .*-e SERVE_PORT=5173'
}

@test "post-run: media port omitted -> no MEDIA_PORT on the viewer (#231)" {
  printf 'network:\n  public_ip: "127.0.0.1"\nlivestream:\n  ports:\n    signal: 49200\n' \
    > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  ! echo "${output}" | grep -qE 'MEDIA_PORT'
}

@test "post-run: media port set -> MEDIA_PORT wired to the viewer (#231, PRD:94)" {
  printf 'network:\n  public_ip: "127.0.0.1"\nlivestream:\n  ports:\n    media: 47998\n' \
    > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker run .*-e MEDIA_PORT=47998'
}

@test "post-run: isaac ports are copied into the Isaac container as an env file (#231)" {
  printf 'network:\n  public_ip: "127.0.0.1"\nlivestream:\n  ports:\n    signal: 49200\n    media: 47998\n    api: 8111\n' \
    > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker cp .*alice-isaac-stream:/etc/isaac/livestream-ports.env'
}

@test "post-run: omitted ports and stream picture skip the env file copy" {
  printf 'network:\n  public_ip: "127.0.0.1"\n' > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  [[ "${output}" != *livestream-ports.env* ]]
}

@test "post-run: a stream picture alone triggers the env file handoff" {
  printf 'livestream:\n  ui: ui\n' > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  grep -Eq '^docker cp .+ alice-isaac-stream:/etc/isaac/livestream-ports\.env$' <<< "${output}"
  run_with_docker_stub 0
  grep -Fxq 'ISAAC_STREAM_UI=ui' "${REPO}/livestream-ports.env"
}

@test "post-run: invalid stream picture aborts before env handoff or viewer startup" {
  printf 'livestream:\n  ui: panels\n  ports:\n    signal: 49200\n' > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 1 ]
  grep -qw scene <<< "${stderr}"
  grep -qw ui <<< "${stderr}"
  [[ "${output}" != *livestream-ports.env* && "${output}" != *"docker run "* ]]
}

@test "post-run: invalid livestream port aborts with rc 1 (#231)" {
  printf 'network:\n  public_ip: "127.0.0.1"\nlivestream:\n  ports:\n    signal: nope\n' \
    > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 1 ]
}

@test "post-run: viewer container name derives from IMAGE_NAME (per-stack)" {
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker rm -f alice-isaac-owv'
  echo "${output}" | grep -qE 'docker run .*--name alice-isaac-owv'
  ! echo "${output}" | grep -qE 'owv-'
}

@test "post-run: a distinct PROJECT_NAME suffixes the viewer and selects its Compose stream container" {
  printf 'USER_NAME=alice\nIMAGE_NAME=isaac\nDOCKER_HUB_USER=alice\nPROJECT_NAME=alice-isaac-demo\n' \
    > "${REPO}/.env.generated"
  printf 'network:\n  public_ip: "127.0.0.1"\n' > "${REPO}/config/host.yaml"
  run_with_docker_stub 0 alice-isaac-demo-stream-1
  diff -u <(echo "cp ${REPO}/config/host.yaml alice-isaac-demo-stream-1:/etc/host.yaml") \
    <(awk '$1 == "cp"' "${DOCKER_LOG}")
  : > "${DOCKER_LOG}"
  POST_RUN_DRYRUN=1 run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  [ ! -s "${DOCKER_LOG}" ]
  echo "${output}" | grep -qE 'docker rm -f alice-isaac-owv-demo'
  echo "${output}" | grep -qE 'docker run .*--name alice-isaac-owv-demo'
  echo "${output}" | grep -qE 'docker cp .*alice-isaac-stream:/etc/host.yaml'
  run grep -qE 'docker cp .*alice-isaac-stream-demo:/etc/host.yaml' <<< "${output}"
  [ "$status" -ne 0 ]
}

@test "post-run: ISAAC_STREAM_CONTAINER retargets the Isaac cp (per-run smoke name, isaac#291)" {
  printf 'network:\n  public_ip: "127.0.0.1"\nlivestream:\n  ports:\n    signal: 49291\n' \
    > "${REPO}/config/host.yaml"
  ISAAC_STREAM_CONTAINER=alice-isaac-stream-isaac-smoke-7-1 \
    run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker cp .* alice-isaac-stream-isaac-smoke-7-1:/etc/host.yaml'
  echo "${output}" | grep -qE 'docker cp .* alice-isaac-stream-isaac-smoke-7-1:/etc/isaac/livestream-ports.env'
  run grep -qE 'docker cp .* alice-isaac-stream:/' <<< "${output}"
  [ "$status" -ne 0 ]
  PROJECT_NAME=alice-isaac-demo ISAAC_STREAM_CONTAINER=alice-isaac-stream-isaac-smoke-7-1 \
    run_with_docker_stub 0 alice-isaac-demo-stream-1
  grep -Fxq "cp ${REPO}/config/host.yaml alice-isaac-stream-isaac-smoke-7-1:/etc/host.yaml" "${DOCKER_LOG}"
  grep -Eq '^cp .* alice-isaac-stream-isaac-smoke-7-1:/etc/isaac/livestream-ports\.env$' "${DOCKER_LOG}"
  [[ "$(<"${DOCKER_LOG}")" != *"ps "* ]]
}

@test "post-run: host.yaml present is copied into the default Isaac container" {
  printf 'network:\n  public_ip: "127.0.0.1"\n' > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker cp .*alice-isaac-stream:/etc/host.yaml'
  ! echo "${output}" | grep -qE 'docker cp .*alice-isaac-stream-[^:]'
  PROJECT_NAME=alice-isaac-demo run_with_docker_stub 0
  grep -Fxq "cp ${REPO}/config/host.yaml alice-isaac-stream:/etc/host.yaml" "${DOCKER_LOG}"
}

@test "post-run: invalid host.yaml aborts with rc 1" {
  printf 'network:\n  public_ip: "a;rm -rf /"\n' > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 1 ]
}

@test "post-run: identity is read from .env.generated, not .env (base A2 model)" {
  rm -f "${REPO}/.env"
  printf 'network:\n  public_ip: "127.0.0.1"\n' > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker cp .*alice-isaac-stream:/etc/host.yaml'
  ! echo "${output}" | grep -qE 'docker cp .*[ ]-isaac-stream:'
  [ "$(awk '/^docker run / {print $NF}' <<< "${output}")" = "${PINNED_IMAGE}" ]
}

@test "post-run: .env overlays .env.generated identity (user override wins)" {
  printf 'USER_NAME=bob\n' > "${REPO}/.env"
  printf 'network:\n  public_ip: "127.0.0.1"\n' > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
  echo "${output}" | grep -qE 'docker cp .*bob-isaac-stream:/etc/host.yaml'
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
  export STUB_STREAM_CONTAINER="${2:-}"
  export DOCKER_LOG="${REPO}/docker.log"
  mkdir -p "${REPO}/bin"
  cat > "${REPO}/bin/docker" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "${DOCKER_LOG}"
if [[ "$1" == ps && " $* " == *" --filter label=com.docker.compose.project=alice-isaac-demo "* &&
      " $* " == *" --filter label=com.docker.compose.service=stream "* && " $* " == *" --format {{.Names}} "* ]]; then
  printf '%s\n' "${STUB_STREAM_CONTAINER}"
fi
if [[ "$1" == cp && "$3" == *:/etc/isaac/livestream-ports.env ]]; then
  cp "$2" "${FILE_PATH}/livestream-ports.env"
fi
if [[ "$1" == image && "$2" == inspect ]]; then
  exit "${INSPECT_STATUS}"
fi
STUB
  chmod +x "${REPO}/bin/docker"
  export PATH="${REPO}/bin:${PATH}"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -eq 0 ]
}

@test "post-run: the copied env file contains the configured stream picture and ports" {
  printf 'livestream:\n  ui: scene\n  ports:\n    signal: 49200\n' > "${REPO}/config/host.yaml"
  run_with_docker_stub 0
  grep -Fxq 'ISAAC_STREAM_UI=scene' "${REPO}/livestream-ports.env"
  grep -Fxq 'ISAAC_SIGNAL_PORT=49200' "${REPO}/livestream-ports.env"
}

@test "post-run: physics_engine alone is handed off to Isaac" {
  for engine in physx newton; do
    printf 'physics_engine: %s\n' "${engine}" > "${REPO}/config/host.yaml"
    run_with_docker_stub 0
    grep -Fxq "ISAAC_PHYSICS_ENGINE=${engine}" "${REPO}/livestream-ports.env"
  done
}

@test "post-run: invalid physics engine aborts before copying host config" {
  printf 'physics_engine: bullet\n' > "${REPO}/config/host.yaml"
  run --separate-stderr "${HOOK}" -t stream -d
  [ "$status" -ne 0 ]
  grep -qw physx <<< "${stderr}"
  grep -qw newton <<< "${stderr}"
  [[ "${output}" != *"docker cp"* ]]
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
