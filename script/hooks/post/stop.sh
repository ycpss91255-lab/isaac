#!/usr/bin/env bash
set -euo pipefail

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

if [ "${POST_RUN_DRYRUN:-0}" = "1" ]; then
  printf 'docker rm -f %s\n' "${wv_container}"
  exit 0
fi

docker rm -f "${wv_container}" >/dev/null 2>&1 || true
exit 0
