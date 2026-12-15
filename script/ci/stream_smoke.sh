#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
timeout_s="${SMOKE_TIMEOUT:-600}"
connect_timeout_s="${SMOKE_CONNECT_TIMEOUT:-120}"
dwell_s="${SMOKE_DWELL:-30}"
poll_s="${SMOKE_POLL:-5}"
log_tail_n="${SMOKE_LOG_TAIL:-60}"
. "${repo_root}/script/owv_image.sh"
viewer_image="${SMOKE_VIEWER_IMAGE:-${OWV_IMAGE}}"
browser_image="${SMOKE_BROWSER_IMAGE:-mcr.microsoft.com/playwright:v1.62.1-noble}"

# shellcheck source=stream_smoke_lib.sh
. "${SMOKE_LIB:-$(dirname "${BASH_SOURCE[0]}")/stream_smoke_lib.sh}"
cd "${repo_root}"
echo "[smoke] load: $(smoke_load_avg)"

ready_markers=(
  'Started primary stream server'
  'App is loaded.'
)
if [[ -n "${SMOKE_READY_MARKERS:-}" ]]; then
  mapfile -t ready_markers <<< "${SMOKE_READY_MARKERS}"
fi

stream_markers=(
  'signaling headers'
  'Client connected to WebRTC server'
)
if [[ -n "${SMOKE_STREAM_MARKERS:-}" ]]; then
  mapfile -t stream_markers <<< "${SMOKE_STREAM_MARKERS}"
fi

USER_NAME=""
IMAGE_NAME="isaac"
WS_PATH=""
# shellcheck source=/dev/null
[ -f "${repo_root}/.env.generated" ] && . "${repo_root}/.env.generated"
# shellcheck source=/dev/null
[ -f "${repo_root}/.env" ] && . "${repo_root}/.env"

_default_project="${DOCKER_HUB_USER:-local}-${IMAGE_NAME}"
smoke_project="${SMOKE_PROJECT:-${PROJECT_NAME:-${_default_project}}-smoke}"
env_backup=""
if [ -f "${repo_root}/.env.generated" ]; then
  env_backup="$(mktemp)"
  cp "${repo_root}/.env.generated" "${env_backup}"
  sed -i "s|^PROJECT_NAME=.*|PROJECT_NAME=${smoke_project}|" \
    "${repo_root}/.env.generated"
fi

project_suffix() {
  if [ "$1" != "${_default_project}" ]; then
    printf -- '-%s' "${1#"${_default_project}-"}"
  fi
}

_suffix="$(project_suffix "${smoke_project}")"
viewer="${USER_NAME}-${IMAGE_NAME}-owv${_suffix}"
client_viewer="${smoke_project}-client-viewer"
client_browser="${smoke_project}-client-browser"
smoke_log="${WS_PATH:-${repo_root}}/isaac-sim/kit/logs/stream-smoke.log"
compose_file="${repo_root}/compose.yaml"
compose_backup=""
cid=""
client_pid=""
stream_config=""

_fixed_stream_line="    container_name: \${USER_NAME}-${IMAGE_NAME}-stream"
if [ -n "${_suffix}" ] && [ -f "${compose_file}" ] \
    && grep -qxF "${_fixed_stream_line}" "${compose_file}"; then
  compose_backup="$(mktemp)"
  cp "${compose_file}" "${compose_backup}"
  sed -i "s|^\(${_fixed_stream_line}\)\$|\1${_suffix}|" "${compose_file}"
fi

compose_smoke() {
  docker compose -p "${smoke_project}" \
    --env-file "${repo_root}/.env.generated" \
    -f "${compose_file}" "$@"
}

compose_smoke_down() {
  COMPOSE_PROFILES='*' compose_smoke down -t 0 --remove-orphans
}

# shellcheck disable=SC2317
cleanup() {
  echo "[smoke] teardown: down project ${smoke_project} + remove viewer ${viewer} + client"
  if [[ -n "${client_pid}" ]]; then
    kill "${client_pid}" 2>/dev/null || true
  fi
  docker rm -f "${client_browser}" "${client_viewer}" >/dev/null 2>&1 || true
  compose_smoke_down >/dev/null 2>&1 || true
  docker rm -f "${viewer}" >/dev/null 2>&1 || true
  if [[ -n "${compose_backup}" ]]; then
    cp "${compose_backup}" "${compose_file}" 2>/dev/null || true
    rm -f "${compose_backup}"
  fi
  if [[ -n "${env_backup}" ]]; then
    cp "${env_backup}" "${repo_root}/.env.generated" 2>/dev/null || true
    rm -f "${env_backup}"
  fi
  if [[ -n "${stream_config}" ]]; then
    rm -f "${stream_config}"
  fi
}
trap cleanup EXIT INT TERM

project_has_service_containers() {
  [ -n "$(docker ps -q --filter label=com.docker.compose.service \
            --filter "label=com.docker.compose.project=$1")" ]
}

reap_stale_smoke_projects() {
  local _prefix="${SMOKE_REAP_PROJECT_PREFIX:-}"
  local _p="" _ids="" _name="" _owner=""
  [ -n "${_prefix}" ] || return 0
  case "${smoke_project}" in
    "${_prefix}"*) ;;
    *)
      echo "[smoke] reap skipped: ${smoke_project} is not under ${_prefix}"
      return 0
      ;;
  esac
  while IFS= read -r _p; do
    case "${_p}" in
      "${_prefix}"*) ;;
      *) continue ;;
    esac
    [ "${_p}" != "${smoke_project}" ] || continue
    if project_has_service_containers "${_p}"; then
      echo "[smoke] reap skipped: ${_p} still has running containers"
      continue
    fi
    _ids="$(docker ps -aq --filter "label=com.docker.compose.project=${_p}")"
    if [ -n "${_ids}" ]; then
      echo "[smoke] reap stale smoke project ${_p}"
      # shellcheck disable=SC2086
      docker rm -f ${_ids} >/dev/null 2>&1 || true
    fi
  done < <(docker ps -a --filter label=com.docker.compose.project \
             --format '{{.Label "com.docker.compose.project"}}' | sort -u)
  local _viewer_glob
  _viewer_glob="${USER_NAME}-${IMAGE_NAME}-owv$(project_suffix "${_prefix}")"
  while IFS= read -r _name; do
    case "${_name}" in
      "${viewer}" | "${client_viewer}" | "${client_browser}") continue ;;
      "${_viewer_glob}"* | "${_prefix}"*-client-viewer \
        | "${_prefix}"*-client-browser) ;;
      *) continue ;;
    esac
    if [ -n "$(docker ps -q --filter "name=^${_name}\$")" ]; then
      case "${_name}" in
        "${_viewer_glob}"*) _owner="${_name#"${USER_NAME}-${IMAGE_NAME}-owv-"}" ;;
        *) _owner="${_name%-client-*}" ;;
      esac
      if [ "${_owner}" = "${_name}" ] || project_has_service_containers "${_owner}"; then
        echo "[smoke] reap skipped: ${_name} is still running"
        continue
      fi
    fi
    echo "[smoke] reap stale smoke container ${_name}"
    docker rm -f "${_name}" >/dev/null 2>&1 || true
  done < <(docker ps -a --format '{{.Names}}')
}

smoke_alive() {
  [ -n "${cid}" ] || return 1
  [ "$(docker inspect -f '{{.State.Running}} {{.RestartCount}}' "${cid}" 2>/dev/null)" = "true 0" ]
}

fail() {
  printf '[smoke] FAIL: %s\n' "$*"
  echo "[smoke] load: $(smoke_load_avg)"
  smoke_log_tail "${smoke_log}" "${log_tail_n}"
  exit 1
}

free_port() {
  local _p
  for (( _p = $1; _p <= $2; _p++ )); do
    if ! smoke_port_in_use "${_p}"; then
      printf '%s\n' "${_p}"
      return 0
    fi
  done
  return 1
}

start_default_client() {
  local _hold="$1" _serve="" _i
  _serve="$(free_port 5180 5299)" \
    || fail "no free port in 5180-5299 for the client viewer"
  echo "[smoke] client viewer ${client_viewer} on :${_serve} -> signal ${signal_port}"
  docker run -d --rm --name "${client_viewer}" --network host \
    --label "com.docker.compose.project=${smoke_project}" \
    -e "PUBLIC_IP=${public_ip}" -e "SIGNALING_SERVER=${public_ip}" -e "MEDIA_PORT=${media_port}" \
    -e "SIGNALING_PORT=${signal_port}" \
    -e "SERVE_PORT=${_serve}" \
    -e VIEWER_UI_MODE=stream-only \
    "${viewer_image}" >/dev/null \
    || fail "client viewer (${viewer_image}) did not start"
  for (( _i = 0; _i < 60; _i++ )); do
    if smoke_port_in_use "${_serve}"; then
      break
    fi
    sleep 1
  done
  (( _i < 60 )) || fail "client viewer never served on :${_serve}"
  echo "[smoke] client browser ${client_browser} (${browser_image})"
  # shellcheck disable=SC2016
  docker run -d --rm --name "${client_browser}" --network host \
    --label "com.docker.compose.project=${smoke_project}" \
    --user pwuser --entrypoint sh "${browser_image}" -c \
    'set -- /ms-playwright/chromium-*/chrome-linux*/chrome
     exec timeout "'"${_hold}"'" "$1" --headless=new --no-sandbox \
       --disable-gpu --mute-audio --disable-background-networking \
       --autoplay-policy=no-user-gesture-required \
       --disable-features=WebRtcHideLocalIpsWithMdns \
       --remote-debugging-port=0 --user-data-dir=/tmp/smoke-profile \
       "http://127.0.0.1:'"${_serve}"'/"' >/dev/null \
    || fail "client browser (${browser_image}) did not start"
}

reap_stale_smoke_projects
echo "[smoke] pre-clean stale project ${smoke_project} + viewer ${viewer} + client"
compose_smoke_down >/dev/null 2>&1 || true
docker rm -f "${viewer}" "${client_browser}" "${client_viewer}" \
  >/dev/null 2>&1 || true
rm -f "${smoke_log}" 2>/dev/null || true

range_start="${SMOKE_PORT_RANGE_START:-$(( 16000 + RANDOM % 14000 ))}"
range_end="${SMOKE_PORT_RANGE_END:-31999}"
port_error="no free port in ${range_start}-${range_end} for the stream signal, media, serve and Kit HTTP ports"
signal_port="$(free_port "${range_start}" "${range_end}")" || fail "${port_error}"
media_port="$(free_port "$(( signal_port + 1 ))" "${range_end}")" || fail "${port_error}"
serve_port="$(free_port "$(( media_port + 1 ))" "${range_end}")" || fail "${port_error}"
http_port="$(free_port "$(( serve_port + 1 ))" "${range_end}")" || fail "${port_error}"

stream_config="$(mktemp .stream-smoke.XXXXXXXX.toml)"
write_stream_override "${stream_config}" "${signal_port}" "${media_port}" "${serve_port}" "${http_port}"
export ISAAC_CONFIG="${stream_config}"
settings="$(python3 -B "${repo_root}/script/local/stream/settings.py" viewer)"
read -r public_ip signal_port media_port _ <<< "${settings}"

if [[ -z "${SMOKE_CLIENT_CMD:-}" ]]; then
  for _img in "${viewer_image}" "${browser_image}"; do
    docker image inspect "${_img}" >/dev/null 2>&1 \
      || docker pull -q "${_img}" >/dev/null \
      || fail "cannot pull client image ${_img}"
  done
fi

echo "[smoke] bring up stream stage (idle container + viewer)"
./script/run.sh -t stream -d

cid="$(compose_smoke ps -q stream 2>/dev/null | head -1)"

echo "[smoke] launch Isaac (detached) in ${cid:-<unresolved>}"
launch_s=${SECONDS}
docker exec -d -e ISAAC_CONFIG "${cid}" \
  sh -c 'exec /usr/local/bin/runheadless-host-config.sh > /isaac-sim/kit/logs/stream-smoke.log 2>&1'


echo "[smoke] wait up to ${timeout_s}s for the stream server + app boot:"
printf '[smoke]   -> %s\n' "${ready_markers[@]}"
rc=0
smoke_wait_for "${smoke_log}" "${timeout_s}" "${poll_s}" \
  "${ready_markers[@]}" || rc=$?
case "${rc}" in
  0)
    load="$(smoke_load_avg)"
    echo "[smoke] load: ${load}"
    echo "[smoke] ready after $(( SECONDS - launch_s ))s (load ${load})"
    echo "[smoke] OK: Isaac WebRTC stream server up and app loaded"
    ;;
  2) fail "stream container (${cid:-<unresolved>}) is no longer running" ;;
  *)
    last=none
    missing=none
    for i in "${!ready_markers[@]}"; do
      if ! smoke_sequence_line "${smoke_log}" "${ready_markers[@]:0:i+1}" >/dev/null 2>&1; then
        missing="${ready_markers[i]}"
        break
      fi
      last="${ready_markers[i]}"
    done
    fail "timeout after ${timeout_s}s (load $(smoke_load_avg));" \
      "last ready marker seen: ${last}; missing: ${missing};" \
      "port ${signal_port} holders: $(smoke_port_holders "${signal_port}");" \
      "port ${media_port} holders: $(smoke_port_holders "${media_port}")"
    ;;
esac

client_hold_s=$(( connect_timeout_s + dwell_s + 30 ))

echo "[smoke] attach client to signaling port ${signal_port}"
if [[ -n "${SMOKE_CLIENT_CMD:-}" ]]; then
  sh -c "${SMOKE_CLIENT_CMD}" >/dev/null 2>&1 &
  client_pid=$!
else
  start_default_client "${client_hold_s}"
fi

echo "[smoke] wait up to ${connect_timeout_s}s for the stream-start sequence:"
printf '[smoke]   -> %s\n' "${stream_markers[@]}"
rc=0
smoke_wait_for "${smoke_log}" "${connect_timeout_s}" "${poll_s}" \
  "${stream_markers[@]}" || rc=$?
case "${rc}" in
  0) echo "[smoke] OK: client attached, WebRTC peer connected" ;;
  2) fail "Kit died while the client was attaching (the #233 regression)" ;;
  *) fail "streams did not start within ${connect_timeout_s}s of the attach" ;;
esac

anchor_line="$(smoke_sequence_line "${smoke_log}" "${stream_markers[@]}")"

echo "[smoke] hold the connection for ${dwell_s}s (poll ${poll_s}s)"
rc=0
smoke_dwell "${smoke_log}" "${dwell_s}" "${poll_s}" "${anchor_line}" || rc=$?
case "${rc}" in
  0) : ;;
  2) fail "Kit died during the ${dwell_s}s dwell (the #233 regression)" ;;
  3) fail "streams stopped during the ${dwell_s}s dwell" ;;
  *) fail "dwell failed with rc ${rc}" ;;
esac

echo "[smoke] PASS: client streamed and Kit survived the ${dwell_s}s dwell"
exit 0
