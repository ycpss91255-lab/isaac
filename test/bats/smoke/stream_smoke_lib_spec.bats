#!/usr/bin/env bats
# bats file_tags=stream

bats_require_minimum_version 1.5.0

setup() {
  load "${BATS_TEST_DIRNAME}/test_helper"
  # shellcheck source=/dev/null
  source "${BATS_TEST_DIRNAME}/stream_smoke_lib.sh"
  LOG="$(mktemp)"
  STATE="$(mktemp -d)"
}

teardown() {
  rm -f "${LOG}"
  rm -rf "${STATE}"
}

write_connected_log() {
  cat > "${LOG}" <<'LOG'
[carb.livestream-rtc.plugin] Streaming server started.
[carb] NetStreamServer::onSignalingHeaders numHeaders: 12
[carb] Stream server: connected stream 0
[carb] onClientEventRaised: NVST_CCE_CONNECTED
[carb] Stream Server: stream0 (video) started
[carb] Stream Server: stream1 (audio) started
[carb] Stream Server: stream2 (input) started
[carb] All Streams connected.
LOG
}

alive_for() {
  local _n="$1"
  printf '0\n' > "${STATE}/calls"
  smoke_alive() {
    local _c
    _c="$(cat "${STATE}/calls")"
    _c=$(( _c + 1 ))
    printf '%s\n' "${_c}" > "${STATE}/calls"
    [ "${_c}" -le "${_n}" ]
  }
}


probe_with_status() {
  local probe_status="$1"
  export viewer_image="test-viewer"
  docker() {
    printf '%s %s %s %s %s %s %s %s\n' "${@:1:7}" "${!#}" > "${STATE}/probe"
    return "${probe_status}"
  }
  run --separate-stderr smoke_port_in_use 49100
  [[ "$(cat "${STATE}/probe")" == "run --rm --network host --entrypoint python3 test-viewer 49100" ]]
}

@test "port_in_use: a busy host network probe returns success" {
  probe_with_status 0
  [[ "${status}" -eq 0 ]]
}

@test "port_in_use: a free host network probe returns one" {
  probe_with_status 1
  [[ "${status}" -eq 1 ]]
}

@test "port_in_use: a failed Docker probe reports the error and treats the port as busy" {
  probe_with_status 125
  [[ "${status}" -eq 0 ]]
  [[ "${stderr}" == *49100* && "${stderr}" == *125* ]]
}


@test "marker_line: present marker prints its 1-based line number" {
  write_connected_log
  run --separate-stderr smoke_marker_line "${LOG}" 'All Streams connected.'
  [ "$status" -eq 0 ]
  [ "${output}" = "8" ]
}

@test "marker_line: absent marker -> rc 1, no stdout" {
  write_connected_log
  run --separate-stderr smoke_marker_line "${LOG}" 'No Such Marker'
  [ "$status" -eq 1 ]
  [ -z "${output}" ]
}

@test "marker_line: missing log file -> rc 1 (no crash)" {
  run --separate-stderr smoke_marker_line "${STATE}/absent.log" 'anything'
  [ "$status" -eq 1 ]
}


@test "sequence_line: in-order markers -> rc 0 + line of the LAST marker" {
  write_connected_log
  run --separate-stderr smoke_sequence_line "${LOG}" \
    'NetStreamServer::onSignalingHeaders' 'NVST_CCE_CONNECTED' \
    'All Streams connected.'
  [ "$status" -eq 0 ]
  [ "${output}" = "8" ]
}

@test "sequence_line: out-of-order markers -> rc 1 naming the unmet marker" {
  write_connected_log
  run --separate-stderr smoke_sequence_line "${LOG}" \
    'All Streams connected.' 'NetStreamServer::onSignalingHeaders'
  [ "$status" -eq 1 ]
  [[ "${stderr}" == *"NetStreamServer::onSignalingHeaders"* ]]
}

@test "sequence_line: truncated attach (no All Streams connected.) -> rc 1" {
  cat > "${LOG}" <<'LOG'
[carb.livestream-rtc.plugin] Streaming server started.
[carb] NetStreamServer::onSignalingHeaders numHeaders: 12
LOG
  run --separate-stderr smoke_sequence_line "${LOG}" \
    'NetStreamServer::onSignalingHeaders' 'All Streams connected.'
  [ "$status" -eq 1 ]
  [[ "${stderr}" == *"All Streams connected."* ]]
}

@test "sequence_line: no markers given -> rc 1 (misuse is not a pass)" {
  write_connected_log
  run --separate-stderr smoke_sequence_line "${LOG}"
  [ "$status" -eq 1 ]
}


@test "drop_line: NVST_CCE_DISCONNECTED after the anchor -> rc 0 + line" {
  write_connected_log
  printf '[carb] onClientEventRaised: NVST_CCE_DISCONNECTED\n' >> "${LOG}"
  run --separate-stderr smoke_drop_line "${LOG}" 8
  [ "$status" -eq 0 ]
  [ "${output}" = "9" ]
}

@test "drop_line: 'Stream Server: streamN ... stopped' after anchor -> rc 0" {
  write_connected_log
  printf '[carb] Stream Server: stream0 (video) stopped\n' >> "${LOG}"
  run --separate-stderr smoke_drop_line "${LOG}" 8
  [ "$status" -eq 0 ]
  [ "${output}" = "9" ]
}

@test "drop_line: Kit 110 'Client disconnected from WebRTC server' after anchor -> rc 0 (isaac#291)" {
  cat > "${LOG}" <<'LOG'
[Info] [omni.kit.livestream.app.plugin] Started primary stream server on signal port 49291 and stream port 47291
[Info] [omni.kit.livestream.webrtc.plugin] Processing 12 signaling headers
[Info] [omni.kit.livestream.webrtc.plugin] Client connected to WebRTC server
[Info] [omni.kit.livestream.webrtc.plugin] Client disconnected from WebRTC server
LOG
  run --separate-stderr smoke_drop_line "${LOG}" 3
  [ "$status" -eq 0 ]
  [ "${output}" = "4" ]
}

@test "drop_line: a drop BEFORE the anchor is ignored (stale prior session)" {
  printf '[carb] onClientEventRaised: NVST_CCE_DISCONNECTED\n' > "${LOG}"
  printf '[carb] All Streams connected.\n' >> "${LOG}"
  run --separate-stderr smoke_drop_line "${LOG}" 2
  [ "$status" -eq 1 ]
}

@test "drop_line: healthy connected log -> rc 1 (nothing dropped)" {
  write_connected_log
  run --separate-stderr smoke_drop_line "${LOG}" 8
  [ "$status" -eq 1 ]
}


@test "alive: default hook is fail-closed (never a silent pass)" {
  run --separate-stderr smoke_alive
  [ "$status" -ne 0 ]
}


@test "wait_for: sequence already complete -> rc 0 without waiting" {
  write_connected_log
  smoke_alive() { return 0; }
  run --separate-stderr smoke_wait_for "${LOG}" 0 1 \
    'NetStreamServer::onSignalingHeaders' 'All Streams connected.'
  [ "$status" -eq 0 ]
}

@test "wait_for: sequence never appears -> rc 1 (timeout)" {
  write_connected_log
  smoke_alive() { return 0; }
  run --separate-stderr smoke_wait_for "${LOG}" 1 1 'Never Appears'
  [ "$status" -eq 1 ]
}

@test "wait_for: Kit dies while waiting -> rc 2 (death, not timeout)" {
  write_connected_log
  smoke_alive() { return 1; }
  run --separate-stderr smoke_wait_for "${LOG}" 5 1 'Never Appears'
  [ "$status" -eq 2 ]
}


@test "dwell: alive + no drop for the whole window -> rc 0" {
  write_connected_log
  smoke_alive() { return 0; }
  run --separate-stderr smoke_dwell "${LOG}" 2 1 8
  [ "$status" -eq 0 ]
}

@test "dwell: Kit SIGKILLed mid-dwell -> rc 2 (the #233 bug)" {
  write_connected_log
  alive_for 1
  run --separate-stderr smoke_dwell "${LOG}" 3 1 8
  [ "$status" -eq 2 ]
  [[ "${stderr}" == *"died"* ]]
}

@test "dwell: streams stop mid-dwell -> rc 3" {
  write_connected_log
  smoke_alive() { return 0; }
  ( sleep 1; printf '[carb] Stream Server: stream0 (video) stopped\n' >> "${LOG}" ) &
  run --separate-stderr smoke_dwell "${LOG}" 4 1 8
  wait
  [ "$status" -eq 3 ]
  [[ "${stderr}" == *"dropped"* ]]
}

@test "dwell: a pre-anchor drop does not fail the window" {
  printf '[carb] onClientEventRaised: NVST_CCE_DISCONNECTED\n' > "${LOG}"
  printf '[carb] All Streams connected.\n' >> "${LOG}"
  smoke_alive() { return 0; }
  run --separate-stderr smoke_dwell "${LOG}" 2 1 2
  [ "$status" -eq 0 ]
}


@test "log_tail: prints the last N lines between markers" {
  write_connected_log
  run --separate-stderr smoke_log_tail "${LOG}" 2
  [ "$status" -eq 0 ]
  [[ "${output}" == *"All Streams connected."* ]]
  [[ "${output}" == *"kit log tail"* ]]
  [[ "${output}" != *"Streaming server started."* ]]
}

@test "log_tail: missing log -> rc 0 and says so (teardown stays safe)" {
  run --separate-stderr smoke_log_tail "${STATE}/absent.log" 5
  [ "$status" -eq 0 ]
  [[ "${output}" == *"no kit log"* ]]
}
