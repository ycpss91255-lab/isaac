#!/usr/bin/env bats
# bats file_tags=stream

bats_require_minimum_version 1.5.0

setup() {
  FAKE="$(mktemp -d)"
  export FAKE
  mkdir -p "${FAKE}/script/ci" "${FAKE}/bin"

  cp "${BATS_TEST_DIRNAME}/owv_image.sh" "${FAKE}/script/"
  cp "${BATS_TEST_DIRNAME}/stream_smoke.sh" "${FAKE}/script/ci/stream_smoke.sh"
  chmod +x "${FAKE}/script/ci/stream_smoke.sh"

  cat > "${FAKE}/.env.generated" <<'ENV'
USER_NAME=alice
IMAGE_NAME=isaac
DOCKER_HUB_USER=alice
PROJECT_NAME=alice-isaac
ENV
  printf 'name: ${PROJECT_NAME}\n' > "${FAKE}/compose.yaml"

  export SMOKE_LIB="${FAKE}/script/ci/stream_smoke_lib.sh"
  cp "${BATS_TEST_DIRNAME}/stream_smoke_lib.sh" "${SMOKE_LIB}"
  cat >> "${SMOKE_LIB}" <<'STUB'

smoke_port_in_use() {
  [[ "$1" == "${STUB_BUSY_PORT:-}" ]]
}
STUB
  printf '#!/bin/sh\nexit 0\n' > "${FAKE}/bin/ss"
  chmod +x "${FAKE}/bin/ss"
  cp -r "${SETUP_TEST_ROOT}/framework" "${SETUP_TEST_ROOT}/config" "${FAKE}/"
  cp -r "${SETUP_TEST_ROOT}/script/local" "${FAKE}/script/"
  printf '[stream]\npublic_ip="localhost"\n' > "${FAKE}/config/config.local.toml"
  export SMOKE_TIMEOUT=1 SMOKE_POLL=1

  export RUN_ARGS_FILE="${FAKE}/run-args.txt"
  export RUN_ENV_FILE="${FAKE}/run-env.txt"
  export RUN_PROJ_FILE="${FAKE}/run-proj.txt"
  export RUN_CFG_FILE="${FAKE}/run-config.txt"
  cat > "${FAKE}/script/run.sh" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$@" >> "${RUN_ARGS_FILE:?}"
grep 'container_name:' compose.yaml >> "${RUN_ENV_FILE}" 2>/dev/null || true
grep '^PROJECT_NAME=' .env.generated >> "${RUN_PROJ_FILE:?}"
printf 'ISAAC_CONFIG=%s\n' "${ISAAC_CONFIG-unset}" >> "${RUN_CFG_FILE:?}"
if [ -n "${ISAAC_CONFIG:-}" ]; then cat "${ISAAC_CONFIG}" >> "${RUN_CFG_FILE}"; fi
exit 0
STUB
  chmod +x "${FAKE}/script/run.sh"

  export DOCKER_ARGS_FILE="${FAKE}/docker-args.txt"
  export STUB_SMOKE_LOG="${FAKE}/isaac-sim/kit/logs/stream-smoke.log"
  cat > "${FAKE}/bin/docker" <<'STUB'
#!/usr/bin/env bash
printf '[profiles=%s] %s\n' "${COMPOSE_PROFILES:-}" "$*" >> "${DOCKER_ARGS_FILE:?}"
case "$*" in
  run\ --rm\ --network\ host\ --entrypoint\ python3\ *)
    printf '%s\n' "${!#}" >> "${FAKE}/probed"
    if [[ -f "${FAKE}/viewer-port" && "${!#}" == "$(cat "${FAKE}/viewer-port")" ]]; then
      exit 0
    fi
    case " ${STUB_BUSY_PORTS:-} " in
      *" ${!#} "*) exit 0 ;;
    esac
    exit 1
    ;;
  run\ -d*SERVE_PORT=*)
    for arg in "$@"; do
      if [[ "${arg}" == SERVE_PORT=* ]]; then
        printf '%s\n' "${arg#*=}" > "${FAKE}/viewer-port"
      fi
    done
    ;;
  *"ps -q stream"*)
    [ "${STUB_ALIVE:-0}" = 1 ] && echo cid0 ;;
  inspect\ -f*)
    if [ "${STUB_ALIVE:-0}" = 1 ]; then
      case "$*" in
        *RestartCount*) echo "true ${STUB_RESTARTS:-0}" ;;
        *) echo true ;;
      esac
    fi ;;
  exec\ -d*runheadless*)
    if [ -n "${STUB_KIT_LOG:-}" ]; then
      mkdir -p "$(dirname "${STUB_SMOKE_LOG}")"
      cp "${STUB_KIT_LOG}" "${STUB_SMOKE_LOG}"
    fi ;;
  *"--format {{.Label \"com.docker.compose.project\"}}"*)
    printf '%s\n' "${STUB_PROJECTS:-}" ;;
  "ps --format {{.Names}} {{.Ports}}")
    printf '%s\n' "${STUB_PORT_MAPPINGS:-}" ;;
  *"--format {{.Names}}"*)
    printf '%s\n' "${STUB_NAMES:-}" ;;
  "ps -aq --filter label=com.docker.compose.project="*)
    _last="${!#}"; echo "id-${_last##*=}" ;;
  "ps -q "*"--filter label=com.docker.compose.project="*)
    _last="${!#}"; _p="${_last##*=}"
    case $'\n'"${STUB_RUNNING_PROJECTS:-}"$'\n' in
      *$'\n'"${_p}"$'\n'*) echo "run-${_p}" ;;
    esac ;;
  "ps -q --filter name="*)
    _last="${!#}"; _n="${_last##*=}"; _n="${_n#^}"; _n="${_n%\$}"
    case $'\n'"${STUB_RUNNING_NAMES:-}"$'\n' in
      *$'\n'"${_n}"$'\n'*) echo "run-${_n}" ;;
    esac ;;
esac
exit 0
STUB
  chmod +x "${FAKE}/bin/docker"
  export PATH="${FAKE}/bin:${PATH}"
  unset SMOKE_REAP_PROJECT_PREFIX SMOKE_CLIENT_CMD STUB_ALIVE STUB_RESTARTS STUB_KIT_LOG \
    STUB_PROJECTS STUB_NAMES STUB_RUNNING_PROJECTS STUB_RUNNING_NAMES \
    STUB_BUSY_PORT STUB_BUSY_PORTS STUB_PORT_MAPPINGS ISAAC_CONFIG SMOKE_PORT_RANGE_START SMOKE_PORT_RANGE_END
}

write_kit110_log() {
  local _out="$1" _connected="${2:-1}"
  cat > "${_out}" <<'LOG'
2026-11-04T08:53:54Z [29,901ms] [Info] [omni.kit.livestream.app.plugin] Started primary stream server on signal port 49291 and stream port 47291
2026-11-04T08:55:58Z [153,318ms] [Info] [omni.kit.app.plugin] [153.392s] Isaac Sim Full Streaming App is loaded.
2026-11-04T08:59:41Z [376,091ms] [Info] [omni.kit.livestream.webrtc.plugin] Processing 12 signaling headers
LOG
  if [ "${_connected}" = 1 ]; then
    printf '%s\n' '2026-11-04T08:59:41Z [376,307ms] [Info] [omni.kit.livestream.webrtc.plugin] Client connected to WebRTC server' >> "${_out}"
  fi
}

teardown() {
  rm -rf "${FAKE}"
}

@test "stream_smoke: writes an override with free signal, media and serve ports and hands it to run.sh and Kit" {
  export SMOKE_PORT_RANGE_START=20000
  run "${FAKE}/script/ci/stream_smoke.sh"

  grep -qxF 'signal_port = 20000' "${RUN_CFG_FILE}"
  grep -qxF 'media_port = 20001' "${RUN_CFG_FILE}"
  grep -qxF 'serve_port = 20002' "${RUN_CFG_FILE}"
  grep -qxF 'extra_args = ["--/exts/omni.services.transport.server.http/port=20003"]' "${RUN_CFG_FILE}"
  loopback="$(printf '%d.%d.%d.%d' 127 0 0 1)"
  grep -qxF "public_ip = \"${loopback}\"" "${RUN_CFG_FILE}"
  grep -qE '^ISAAC_CONFIG=[^ ]+\.toml$' "${RUN_CFG_FILE}"
  grep -qF 'exec -d -e ISAAC_CONFIG ' "${DOCKER_ARGS_FILE}"
}

@test "stream_smoke: skips busy host ports when choosing, probing TCP and UDP in the host network namespace" {
  export SMOKE_LIB="${BATS_TEST_DIRNAME}/stream_smoke_lib.sh"
  export SMOKE_PORT_RANGE_START=20000 STUB_BUSY_PORTS="20001 20003"
  run "${FAKE}/script/ci/stream_smoke.sh"

  grep -qxF 'signal_port = 20000' "${RUN_CFG_FILE}"
  grep -qxF 'media_port = 20002' "${RUN_CFG_FILE}"
  grep -qxF 'serve_port = 20004' "${RUN_CFG_FILE}"
  grep -qxF 'extra_args = ["--/exts/omni.services.transport.server.http/port=20005"]' "${RUN_CFG_FILE}"
  grep -qxF 20001 "${FAKE}/probed"
  grep -qxF 20003 "${FAKE}/probed"
}

@test "stream_smoke: ignores the configured ports, so a busy default viewer port cannot fail the run" {
  printf '[stream]\npublic_ip="localhost"\nsignal_port=49291\nmedia_port=47291\nserve_port=5173\n' > "${FAKE}/config/config.local.toml"
  export SMOKE_PORT_RANGE_START=20000 STUB_BUSY_PORT=5173
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ -f "${RUN_ARGS_FILE}" ]
  grep -qxF 'serve_port = 20002' "${RUN_CFG_FILE}"
  run grep -E '5173|49291|47291' "${RUN_CFG_FILE}"
  [ "${status}" -ne 0 ]
}

@test "stream_smoke: attaches the client to the chosen signal port" {
  export SMOKE_PORT_RANGE_START=20000
  write_kit110_log "${FAKE}/kit.log"
  export STUB_KIT_LOG="${FAKE}/kit.log" STUB_ALIVE=1 SMOKE_CLIENT_CMD=true SMOKE_DWELL=1
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ "${status}" -eq 0 ]
  [[ "${output}" == *"[smoke] attach client to signaling port 20000"* ]]
}

@test "stream_smoke: fails before bring-up when no free port range is left" {
  export SMOKE_PORT_RANGE_START=31999
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ "${status}" -ne 0 ]
  [ ! -e "${RUN_ARGS_FILE}" ]
  [[ "${output}" == *"[smoke] FAIL: no free"* ]]
}

@test "stream_smoke: removes the override file on exit and leaves the caller's ISAAC_CONFIG unused" {
  printf '[stream]\nserve_port=5173\n' > "${FAKE}/lab.toml"
  export SMOKE_PORT_RANGE_START=20000 ISAAC_CONFIG=lab.toml
  run "${FAKE}/script/ci/stream_smoke.sh"

  run bash -c 'ls "$1"/.stream-smoke.*.toml' _ "${FAKE}"
  [ "${status}" -ne 0 ]
  [ -f "${FAKE}/lab.toml" ]
  grep -qxF 'serve_port = 20002' "${RUN_CFG_FILE}"
}

@test "stream_smoke: brings the stack up under a distinct PROJECT_NAME, no --instance (owv#55)" {
  export SMOKE_PROJECT=alice-isaac-demo
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ -f "${RUN_ARGS_FILE}" ]

  grep -qx -- '-t' "${RUN_ARGS_FILE}"
  grep -qx -- 'stream' "${RUN_ARGS_FILE}"
  grep -qx -- '-d' "${RUN_ARGS_FILE}"
  run grep -qx -- '--instance' "${RUN_ARGS_FILE}"
  [ "$status" -ne 0 ]
  grep -qxF 'PROJECT_NAME=alice-isaac-demo' "${RUN_PROJ_FILE}"
  grep -qxF 'PROJECT_NAME=alice-isaac' "${FAKE}/.env.generated"
}

@test "stream_smoke: resolves the stream container BY PROJECT, not by a global name (owv#55)" {
  export SMOKE_PROJECT=alice-isaac-demo
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ -f "${DOCKER_ARGS_FILE}" ]
  grep -qE 'compose -p alice-isaac-demo .* ps -q stream' "${DOCKER_ARGS_FILE}"
}

@test "stream_smoke: teardown is project-scoped + the per-project viewer, not the bare name or literal owv (owv#55, isaac#238)" {
  export SMOKE_PROJECT=alice-isaac-demo
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ -f "${DOCKER_ARGS_FILE}" ]

  grep -qE 'compose -p alice-isaac-demo .* down' "${DOCKER_ARGS_FILE}"
  grep -qE 'rm -f alice-isaac-owv-demo' "${DOCKER_ARGS_FILE}"

  run grep -qE 'rm -f alice-isaac-stream' "${DOCKER_ARGS_FILE}"
  [ "$status" -ne 0 ]
  run grep -qE 'rm -f owv( |$)' "${DOCKER_ARGS_FILE}"
  [ "$status" -ne 0 ]
}

@test "stream_smoke: project defaults to '<derived>-smoke' when SMOKE_PROJECT is unset (owv#55)" {
  unset SMOKE_PROJECT
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ -f "${RUN_ARGS_FILE}" ]
  [ -f "${DOCKER_ARGS_FILE}" ]

  grep -qxF 'PROJECT_NAME=alice-isaac-smoke' "${RUN_PROJ_FILE}"
  grep -qxF 'PROJECT_NAME=alice-isaac' "${FAKE}/.env.generated"
  grep -qE 'compose -p alice-isaac-smoke .* down' "${DOCKER_ARGS_FILE}"
  grep -qE 'rm -f alice-isaac-owv-smoke' "${DOCKER_ARGS_FILE}"
}

@test "stream_smoke: the stream container gets a per-run name, compose.yaml is restored (isaac#291)" {
  cat > "${FAKE}/compose.yaml" <<'YAML'
name: ${PROJECT_NAME}
services:
  devel:
    container_name: ${USER_NAME}-isaac
  stream:
    container_name: ${USER_NAME}-isaac-stream
YAML
  cp "${FAKE}/compose.yaml" "${FAKE}/compose.orig"
  export SMOKE_PROJECT=isaac-smoke-7-1
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ -f "${RUN_ENV_FILE}" ]
  grep -qxF '    container_name: ${USER_NAME}-isaac-stream-isaac-smoke-7-1' "${RUN_ENV_FILE}"
  grep -qxF '    container_name: ${USER_NAME}-isaac' "${RUN_ENV_FILE}"
  cmp -s "${FAKE}/compose.orig" "${FAKE}/compose.yaml"
}

@test "stream_smoke: teardown activates every profile so the profiled stream service is removed (isaac#291)" {
  export SMOKE_PROJECT=alice-isaac-demo
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ -f "${DOCKER_ARGS_FILE}" ]
  grep -qE '^\[profiles=\*\] compose -p alice-isaac-demo .* down' "${DOCKER_ARGS_FILE}"
  run grep -qE '^\[profiles=\] compose -p alice-isaac-demo .* down' "${DOCKER_ARGS_FILE}"
  [ "$status" -ne 0 ]
}

@test "stream_smoke: reaps only finished OTHER runs under SMOKE_REAP_PROJECT_PREFIX, never a running run or a developer stack (isaac#291, isaac#754)" {
  export SMOKE_PROJECT=isaac-smoke-9-1
  export SMOKE_REAP_PROJECT_PREFIX=isaac-smoke-
  export STUB_PROJECTS=$'alice-isaac\nisaac-smoke-7-1\nisaac-smoke-8-1\nisaac-smoke-9-1\nisaac-perf'
  export STUB_NAMES=$'alice-isaac-stream\nalice-isaac-owv\nalice-isaac-owv-isaac-smoke-7-1\nisaac-smoke-7-1-client-browser\nalice-isaac-owv-isaac-smoke-8-1\nisaac-smoke-8-1-client-browser\nalice-isaac-owv-isaac-smoke-9-1\nisaac-perf-viewer-i1'
  export STUB_RUNNING_PROJECTS=$'isaac-smoke-8-1'
  export STUB_RUNNING_NAMES=$'alice-isaac-owv-isaac-smoke-8-1\nisaac-smoke-8-1-client-browser'
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ -f "${DOCKER_ARGS_FILE}" ]
  grep -qE '\] rm -f id-isaac-smoke-7-1$' "${DOCKER_ARGS_FILE}"
  grep -qE '\] rm -f alice-isaac-owv-isaac-smoke-7-1$' "${DOCKER_ARGS_FILE}"
  grep -qE '\] rm -f isaac-smoke-7-1-client-browser$' "${DOCKER_ARGS_FILE}"
  run grep -qE 'rm -f id-(alice-isaac|isaac-perf|isaac-smoke-9-1|isaac-smoke-8-1)$' "${DOCKER_ARGS_FILE}"
  [ "$status" -ne 0 ]
  run grep -qE 'rm -f (alice-isaac-stream|alice-isaac-owv|isaac-perf-viewer-i1|alice-isaac-owv-isaac-smoke-8-1|isaac-smoke-8-1-client-browser)$' "${DOCKER_ARGS_FILE}"
  [ "$status" -ne 0 ]
}

@test "stream_smoke: no stale-project sweep unless SMOKE_REAP_PROJECT_PREFIX owns the run (isaac#291)" {
  export SMOKE_PROJECT=alice-isaac-demo
  export STUB_PROJECTS=$'isaac-smoke-8-1'
  run "${FAKE}/script/ci/stream_smoke.sh"
  run grep -qE 'ps -aq --filter label=com.docker.compose.project=' "${DOCKER_ARGS_FILE}"
  [ "$status" -ne 0 ]

  : > "${DOCKER_ARGS_FILE}"
  export SMOKE_REAP_PROJECT_PREFIX=isaac-smoke-
  run "${FAKE}/script/ci/stream_smoke.sh"
  run grep -qE 'rm -f id-isaac-smoke-8-1' "${DOCKER_ARGS_FILE}"
  [ "$status" -ne 0 ]
}

@test "stream_smoke: a Kit 110 log with a connected peer passes on the default markers (isaac#291)" {
  write_kit110_log "${FAKE}/kit.log" 1
  export STUB_KIT_LOG="${FAKE}/kit.log" STUB_ALIVE=1
  export SMOKE_PROJECT=alice-isaac-demo SMOKE_CLIENT_CMD=true
  export SMOKE_TIMEOUT=2 SMOKE_CONNECT_TIMEOUT=2 SMOKE_DWELL=1 SMOKE_POLL=1
  run "${FAKE}/script/ci/stream_smoke.sh"
  [ "$status" -eq 0 ]
  [[ "${output}" == *"[smoke] PASS"* ]]
}

@test "stream_smoke: a peer that never completes the WebRTC handshake fails the attach (isaac#291)" {
  write_kit110_log "${FAKE}/kit.log" 0
  export STUB_KIT_LOG="${FAKE}/kit.log" STUB_ALIVE=1
  export SMOKE_PROJECT=alice-isaac-demo SMOKE_CLIENT_CMD=true
  export SMOKE_TIMEOUT=2 SMOKE_CONNECT_TIMEOUT=2 SMOKE_DWELL=1 SMOKE_POLL=1
  run "${FAKE}/script/ci/stream_smoke.sh"
  [ "$status" -eq 1 ]
  [[ "${output}" == *"streams did not start"* ]]
}

@test "stream_smoke: a stream container that restarted fails even though it is Running now (isaac#461)" {
  write_kit110_log "${FAKE}/kit.log" 1
  export STUB_KIT_LOG="${FAKE}/kit.log" STUB_ALIVE=1 STUB_RESTARTS=4
  export SMOKE_PROJECT=alice-isaac-demo SMOKE_CLIENT_CMD=true
  export SMOKE_TIMEOUT=2 SMOKE_CONNECT_TIMEOUT=2 SMOKE_DWELL=1 SMOKE_POLL=1
  run "${FAKE}/script/ci/stream_smoke.sh"
  [ "$status" -ne 0 ]
  [[ "${output}" != *"[smoke] PASS"* ]]
}

@test "stream_smoke: free_port skips a busy host port and checks the selected viewer port again" {
  export SMOKE_LIB="${BATS_TEST_DIRNAME}/stream_smoke_lib.sh"
  local held_port=5180 serve
  export STUB_BUSY_PORTS="${held_port}"
  write_kit110_log "${FAKE}/kit.log"
  export STUB_KIT_LOG="${FAKE}/kit.log" STUB_ALIVE=1 SMOKE_DWELL=0

  run timeout -k 2 8 "${FAKE}/script/ci/stream_smoke.sh"
  grep -qxF "${held_port}" "${FAKE}/probed"
  [[ "${status}" -eq 0 ]]
  serve="$(cat "${FAKE}/viewer-port")"
  [[ "${serve}" -gt "${held_port}" && "${serve}" -le 5299 ]]
  [[ "$(grep -cxF "${serve}" "${FAKE}/probed")" -eq 2 ]]
  grep -qF "http://127.0.0.1:${serve}/" "${DOCKER_ARGS_FILE}"
}

@test "stream_smoke: reports load at startup and elapsed time and load at readiness (isaac#497)" {
  write_kit110_log "${FAKE}/kit.log"
  export STUB_KIT_LOG="${FAKE}/kit.log" STUB_ALIVE=1 SMOKE_CLIENT_CMD=true SMOKE_DWELL=1
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ "${status}" -eq 0 ]
  local avg='[0-9]+([.][0-9]+)?'
  local loads="${avg} ${avg} ${avg}"
  local startup="${output%%\[smoke\] bring up*}"
  local ready="${output#*\[smoke\] launch Isaac}"
  ready="${ready%%\[smoke\] attach client*}"
  grep -Ex "\\[smoke\\] load: ${loads}" <<< "${startup}"
  grep -Ex "\\[smoke\\] load: ${loads}" <<< "${ready}"
  grep -Ex "\\[smoke\\] ready after [0-9]+s \\(load ${loads}\\)" <<< "${ready}"
}

@test "stream_smoke: ready timeout reports load, marker progress and port holders (isaac#497)" {
  printf '%s\n' 'Started primary stream server' > "${FAKE}/kit.log"
  export STUB_KIT_LOG="${FAKE}/kit.log" STUB_ALIVE=1 SMOKE_PORT_RANGE_START=20000
  export STUB_PORT_MAPPINGS=$'signal-owner 0.0.0.0:20000->20000/tcp\nmedia-owner 0.0.0.0:20001->20001/udp'
  run "${FAKE}/script/ci/stream_smoke.sh"

  [ "${status}" -ne 0 ]
  local failure="${output#*\[smoke\] FAIL:}"
  failure="${failure%%---- kit log tail*}"
  [[ "${output}" == *"[smoke] FAIL:"* ]]
  [[ "${failure}" == *"timeout after ${SMOKE_TIMEOUT}s"* ]]
  grep -v '^\[smoke\] load:' <<< "${failure}" | grep -w load
  [[ "${failure}" == *"Started primary stream server"* ]]
  [[ "${failure}" == *"App is loaded."* ]]
  [[ "${failure}" == *20000* && "${failure}" == *signal-owner* ]]
  [[ "${failure}" == *20001* && "${failure}" == *media-owner* ]]
}

@test "stream_smoke: client viewer runs in stream-only mode and client viewer and browser carry the smoke project label (isaac#812)" {
  export SMOKE_PROJECT=isaac-smoke-9-1
  export SMOKE_LIB="${BATS_TEST_DIRNAME}/stream_smoke_lib.sh"
  write_kit110_log "${FAKE}/kit.log"
  export STUB_KIT_LOG="${FAKE}/kit.log" STUB_ALIVE=1 SMOKE_DWELL=0
  run timeout -k 2 8 "${FAKE}/script/ci/stream_smoke.sh"

  grep -qE '\] run -d --rm --name isaac-smoke-9-1-client-viewer .*--label com\.docker\.compose\.project=isaac-smoke-9-1 ' "${DOCKER_ARGS_FILE}"
  grep -qE '\] run -d --rm --name isaac-smoke-9-1-client-viewer .*-e VIEWER_UI_MODE=stream-only ' "${DOCKER_ARGS_FILE}"
  grep -qE '\] run -d --rm --name isaac-smoke-9-1-client-browser .*--label com\.docker\.compose\.project=isaac-smoke-9-1 ' "${DOCKER_ARGS_FILE}"
}

@test "stream_smoke: reaps a still-running viewer whose project has no running service container, keeps one whose project is alive (isaac#812)" {
  export SMOKE_PROJECT=isaac-smoke-9-1
  export SMOKE_REAP_PROJECT_PREFIX=isaac-smoke-
  export STUB_PROJECTS=$'isaac-smoke-7-1\nisaac-smoke-8-1\nisaac-smoke-9-1'
  export STUB_NAMES=$'alice-isaac-owv-isaac-smoke-7-1\nisaac-smoke-7-1-client-viewer\nisaac-smoke-7-1-client-browser\nalice-isaac-owv-isaac-smoke-8-1\nisaac-smoke-8-1-client-browser'
  export STUB_RUNNING_PROJECTS=$'isaac-smoke-8-1'
  export STUB_RUNNING_NAMES=$'alice-isaac-owv-isaac-smoke-7-1\nisaac-smoke-7-1-client-viewer\nisaac-smoke-7-1-client-browser\nalice-isaac-owv-isaac-smoke-8-1\nisaac-smoke-8-1-client-browser'
  run "${FAKE}/script/ci/stream_smoke.sh"

  grep -qE '\] rm -f alice-isaac-owv-isaac-smoke-7-1$' "${DOCKER_ARGS_FILE}"
  grep -qE '\] rm -f isaac-smoke-7-1-client-viewer$' "${DOCKER_ARGS_FILE}"
  grep -qE '\] rm -f isaac-smoke-7-1-client-browser$' "${DOCKER_ARGS_FILE}"
  run grep -qE 'rm -f (alice-isaac-owv-isaac-smoke-8-1|isaac-smoke-8-1-client-browser)$' "${DOCKER_ARGS_FILE}"
  [ "$status" -ne 0 ]
}
