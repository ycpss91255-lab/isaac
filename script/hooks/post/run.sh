#!/usr/bin/env bash
set -euo pipefail

launch_args=("$@")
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
_docker() {
  if [ "${POST_RUN_DRYRUN:-0}" = "1" ]; then
    printf 'docker'; printf ' %s' "$@"; printf '\n'
  else
    docker "$@"
  fi
}

settings="$(python3 -B "${repo_root}/script/local/stream/settings.py" viewer "${launch_args[@]}")"
read -r viewer_host port_signal port_media port_serve startup_timeout <<< "${settings}"

if [[ "${POST_RUN_DRYRUN:-0}" == 1 ]] || ! docker image inspect "${wv_image}" >/dev/null 2>&1; then
  _docker pull "${wv_image}"
fi

if [ "${POST_RUN_DRYRUN:-0}" = "1" ]; then
  printf 'docker rm -f %s\n' "${wv_container}"
else
  docker rm -f "${wv_container}" >/dev/null 2>&1 || true
fi

_docker run --rm -d --name "${wv_container}" --network=host \
  --label "com.docker.compose.project=${PROJECT_NAME:-${_default_project}}" \
  -e "PUBLIC_IP=${viewer_host}" -e "SIGNALING_SERVER=${viewer_host}" \
  -e "SIGNALING_PORT=${port_signal}" -e "MEDIA_PORT=${port_media}" -e "SERVE_PORT=${port_serve}" \
  -e "VIEWER_UI_MODE=stream-only" \
  "${wv_image}"

if [[ "${POST_RUN_DRYRUN:-0}" != 1 ]]; then
  if ! "${repo_root}/script/local/run/viewer_url.sh" "${wv_container}" "${viewer_host}" "${port_serve}" "${startup_timeout}"; then
    docker stop "${wv_container}" >/dev/null
    exit 1
  fi
fi

exit 0
