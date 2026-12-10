#!/usr/bin/env bash
set -euo pipefail

target="devel"; detach=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    -t|--target) target="${2:-}"; shift 2 ;;
    --target=*) target="${1#*=}"; shift ;;
    -d|--detach) detach=1; shift ;;
    --) shift; break ;;
    *) shift ;;
  esac
done

[ "${target}" = "stream" ] || exit 0
[ "${detach}" -eq 1 ] || exit 0
[ "${ISAAC_SKIP_STREAM_POST_RUN:-0}" = 1 ] && exit 0

repo_root="${FILE_PATH:-$(pwd -P)}"

USER_NAME=""; IMAGE_NAME="isaac"
# shellcheck source=/dev/null
[ -f "${repo_root}/.env.generated" ] && . "${repo_root}/.env.generated"
# shellcheck source=/dev/null
[ -f "${repo_root}/.env" ] && . "${repo_root}/.env"

_default_project="${DOCKER_HUB_USER:-local}-${IMAGE_NAME}"
if [ -n "${PROJECT_NAME:-}" ] && [ "${PROJECT_NAME}" != "${_default_project}" ]; then
  _viewer_suffix="-${PROJECT_NAME#"${_default_project}-"}"
else
  _viewer_suffix=""
fi
wv_container="${USER_NAME}-${IMAGE_NAME}-owv${_viewer_suffix}"
wv_image="${OWV_IMAGE:-ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0}"
host_yaml="${repo_root}/config/host.yaml"

_docker() {
  if [ "${POST_RUN_DRYRUN:-0}" = "1" ]; then
    printf 'docker'; printf ' %s' "$@"; printf '\n'
  else
    docker "$@"
  fi
}

# shellcheck source=/dev/null
. "${HOST_YAML_LIB:-${repo_root}/script/host_yaml.sh}"

viewer_host="$(resolve_public_ip "${host_yaml}")" || exit 1
stream_ui="$(resolve_stream_ui "${host_yaml}")" || exit 1
physics_engine="$(resolve_physics_engine "${host_yaml}")" || exit 1
port_signal="$(resolve_port "${host_yaml}" signal)" || exit 1
port_media="$(resolve_port "${host_yaml}" media)"   || exit 1
port_serve="$(resolve_port "${host_yaml}" serve)"   || exit 1
port_api="$(resolve_port "${host_yaml}" api)"       || exit 1

hy_mount=()
if [ -f "${host_yaml}" ]; then
  isaac_container="${ISAAC_STREAM_CONTAINER:-}"
  if [[ -z "${isaac_container}" && "${POST_RUN_DRYRUN:-0}" != 1 ]]; then
    isaac_container="$(docker ps --filter "label=com.docker.compose.project=${PROJECT_NAME:-${_default_project}}" \
      --filter label=com.docker.compose.service=stream --format '{{.Names}}')"
    isaac_container="${isaac_container%%$'\n'*}"
  fi
  isaac_container="${isaac_container:-${USER_NAME}-${IMAGE_NAME}-stream}"
  _docker cp "${host_yaml}" "${isaac_container}:/etc/host.yaml"
  hy_mount=(-v "${host_yaml}:/etc/host.yaml:ro")
fi
isaac_env=()
if [ -n "${physics_engine}" ]; then isaac_env+=("ISAAC_PHYSICS_ENGINE=${physics_engine}"); fi
if [ -n "${stream_ui}" ];   then isaac_env+=("ISAAC_STREAM_UI=${stream_ui}"); fi
if [ -n "${port_signal}" ]; then isaac_env+=("ISAAC_SIGNAL_PORT=${port_signal}"); fi
if [ -n "${port_media}" ];  then isaac_env+=("ISAAC_MEDIA_PORT=${port_media}"); fi
if [ -n "${port_api}" ];    then isaac_env+=("ISAAC_API_PORT=${port_api}"); fi
if [ "${#isaac_env[@]}" -gt 0 ] && [ -f "${host_yaml}" ]; then
  isaac_env_file="$(mktemp)"
  printf '%s\n' "${isaac_env[@]}" > "${isaac_env_file}"
  chmod 0644 "${isaac_env_file}"
  _docker cp "${isaac_env_file}" "${isaac_container}:/etc/isaac/livestream-ports.env"
  rm -f "${isaac_env_file}"
fi

if [[ "${POST_RUN_DRYRUN:-0}" == 1 ]] || ! docker image inspect "${wv_image}" >/dev/null 2>&1; then
  _docker pull "${wv_image}"
fi

if [ "${POST_RUN_DRYRUN:-0}" = "1" ]; then
  printf 'docker rm -f %s\n' "${wv_container}"
else
  docker rm -f "${wv_container}" >/dev/null 2>&1 || true
fi

viewer_env=(-e "SIGNALING_PORT=${port_signal:-49100}" -e "SERVE_PORT=${port_serve:-5173}")
if [ -n "${port_media}" ]; then viewer_env+=(-e "MEDIA_PORT=${port_media}"); fi

_docker run --rm -d --name "${wv_container}" --network=host \
  --label "com.docker.compose.project=${PROJECT_NAME:-${_default_project}}" \
  ${hy_mount[@]+"${hy_mount[@]}"} \
  "${viewer_env[@]}" \
  -e "VIEWER_UI_MODE=stream-only" \
  "${wv_image}"

if [[ "${ISAAC_PRINT_VIEWER_URL:-0}" == 1 && "${POST_RUN_DRYRUN:-0}" != 1 ]]; then
  "${repo_root}/script/local/run/viewer_url.sh" "${wv_container}" "${viewer_host:-localhost}" || true
fi

exit 0
