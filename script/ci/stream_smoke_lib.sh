#!/usr/bin/env bash

if [[ -z "${SMOKE_DROP_REGEX:-}" ]]; then
  SMOKE_DROP_REGEX='Client disconnected from WebRTC server'
  SMOKE_DROP_REGEX+='|NVST_CCE_DISCONNECTED'
  SMOKE_DROP_REGEX+='|Stream Server: stream[0-9]+.*stopped'
fi

smoke_port_in_use() {
  local port="${1:?missing port}"
  (exec 3<>"/dev/tcp/127.0.0.1/${port}") 2>/dev/null && return 0
  command -v ss >/dev/null && [[ -n "$(ss -H -ltun "sport = :${port}" 2>/dev/null)" ]]
}

smoke_load_avg() {
  cut -d' ' -f1-3 /proc/loadavg
}

smoke_port_holders() {
  local port="${1:?missing port}" holders
  holders="$({
    docker ps --format '{{.Names}} {{.Ports}}' 2>/dev/null | grep -wF -- "${port}" || true
    if command -v ss >/dev/null; then
      ss -ltnup -H "sport = :${port}" 2>/dev/null || true
    fi
  } | paste -sd ' ' -)"
  printf '%s\n' "${holders:-unknown}"
}

smoke_alive() {
  echo "[smoke] smoke_alive: no liveness probe bound (caller must override)" >&2
  return 1
}

smoke_marker_line() {
  local _log="${1:?smoke_marker_line: missing log}"
  local _marker="${2:?smoke_marker_line: missing marker}"
  local _line=""
  [[ -f "${_log}" ]] || return 1
  _line="$(grep -nF -m1 -e "${_marker}" "${_log}" 2>/dev/null | cut -d: -f1)"
  [[ -n "${_line}" ]] || return 1
  printf '%s\n' "${_line}"
}

smoke_sequence_line() {
  local _log="${1:?smoke_sequence_line: missing log}"
  shift
  if (( $# == 0 )); then
    echo "[smoke] smoke_sequence_line: no markers given" >&2
    return 1
  fi
  if [[ ! -f "${_log}" ]]; then
    echo "[smoke] smoke_sequence_line: no kit log at ${_log}" >&2
    return 1
  fi
  local _from=0 _marker="" _rel=""
  for _marker in "$@"; do
    _rel="$(tail -n "+$(( _from + 1 ))" "${_log}" \
      | grep -nF -m1 -e "${_marker}" | cut -d: -f1)"
    if [[ -z "${_rel}" ]]; then
      printf '[smoke] missing marker (in order): %s\n' "${_marker}" >&2
      return 1
    fi
    _from=$(( _from + _rel ))
  done
  printf '%s\n' "${_from}"
}

smoke_drop_line() {
  local _log="${1:?smoke_drop_line: missing log}"
  local _after="${2:-0}"
  [[ -f "${_log}" ]] || return 1
  awk -v after="${_after}" -v re="${SMOKE_DROP_REGEX}" '
    NR <= after { next }
    $0 ~ re     { print NR; found = 1; exit }
    END         { if (!found) exit 1 }
  ' "${_log}"
}

smoke_log_tail() {
  local _log="${1:?smoke_log_tail: missing log}"
  local _n="${2:-60}"
  printf -- '---- kit log tail (%s, last %s lines) ----\n' "${_log}" "${_n}"
  if [[ -f "${_log}" ]]; then
    tail -n "${_n}" "${_log}" || true
  else
    printf '(no kit log at %s)\n' "${_log}"
  fi
  printf -- '---- end kit log tail ----\n'
}

smoke_wait_for() {
  local _log="${1:?smoke_wait_for: missing log}"
  local _timeout="${2:?smoke_wait_for: missing timeout}"
  local _poll="${3:?smoke_wait_for: missing poll}"
  shift 3
  local _deadline=$(( SECONDS + _timeout ))
  while :; do
    if ! smoke_alive; then
      echo "[smoke] wait: liveness lost before the sequence was reached" >&2
      return 2
    fi
    if smoke_sequence_line "${_log}" "$@" >/dev/null 2>&1; then
      return 0
    fi
    (( SECONDS < _deadline )) || break
    sleep "${_poll}"
  done
  smoke_sequence_line "${_log}" "$@" >/dev/null || true
  printf '[smoke] wait: sequence not reached within %ss\n' "${_timeout}" >&2
  return 1
}

smoke_dwell() {
  local _log="${1:?smoke_dwell: missing log}"
  local _dwell="${2:?smoke_dwell: missing dwell}"
  local _poll="${3:?smoke_dwell: missing poll}"
  local _anchor="${4:-0}"
  local _start="${SECONDS}"
  local _deadline=$(( SECONDS + _dwell ))
  local _drop=""
  while (( SECONDS < _deadline )); do
    sleep "${_poll}"
    if ! smoke_alive; then
      printf '[smoke] dwell: process died after %ss of the %ss window\n' \
        "$(( SECONDS - _start ))" "${_dwell}" >&2
      return 2
    fi
    if _drop="$(smoke_drop_line "${_log}" "${_anchor}")"; then
      printf '[smoke] dwell: streams dropped at line %s, %ss into %ss\n' \
        "${_drop}" "$(( SECONDS - _start ))" "${_dwell}" >&2
      return 3
    fi
  done
  return 0
}
