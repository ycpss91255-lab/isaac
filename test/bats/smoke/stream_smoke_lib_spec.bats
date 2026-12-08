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


unused_tcp_port() {
  local port=47998
  while (exec 3<>"/dev/tcp/127.0.0.1/${port}") 2>/dev/null; do
    port=$((port + 1))
  done
  printf '%s\n' "${port}"
}

@test "port_in_use: a UDP-only listener is busy" {
  UDP_PORT="$(unused_tcp_port)"
  export UDP_PORT
  cat > "${STATE}/ss" <<'STUB'
#!/usr/bin/env bash
if [[ " $* " == *" sport = :${UDP_PORT} "* &&
      " $* " =~ [[:space:]](-[[:alpha:]]*u[[:alpha:]]*|--udp)[[:space:]] ]]; then
  printf 'udp UNCONN 0 0 0.0.0.0:%s 0.0.0.0:*\n' "${UDP_PORT}"
fi
STUB
  chmod +x "${STATE}/ss"
  export PATH="${STATE}:${PATH}"

  run --separate-stderr smoke_port_in_use "${UDP_PORT}"
  [ "$status" -eq 0 ]
}

@test "port_in_use: an empty ss result and a closed TCP port are free" {
  local port
  port="$(unused_tcp_port)"
  printf '#!/bin/sh\nexit 0\n' > "${STATE}/ss"
  chmod +x "${STATE}/ss"
  export PATH="${STATE}:${PATH}"

  run --separate-stderr smoke_port_in_use "${port}"
  [ "$status" -ne 0 ]
}

@test "port_in_use: a TCP listener is busy when ss is absent" {
  local port
  coproc { python3 -c '
import socket, sys
try:
    listener = socket.socket()
except PermissionError:
    print("socket-denied", flush=True)
    sys.exit(0)
with listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    print(listener.getsockname()[1], flush=True)
    sys.stdin.read()
'; }
  read -r port <&"${COPROC[0]}"
  if [[ "${port}" == socket-denied ]]; then
    skip "runner denies creating TCP sockets"
  fi

  ( PATH="${STATE}"; smoke_port_in_use "${port}" )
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
