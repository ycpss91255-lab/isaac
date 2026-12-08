#!/usr/bin/env bash

set -euo pipefail

_ISAAC_SHARED_IMAGE="isaac"

_identity_cd_root() {
  local _root="${1:-${FILE_PATH:-}}"
  if [[ -z "${_root}" ]]; then
    _root="$(dirname -- "${BASH_SOURCE[0]}")/.."
  fi
  CDPATH='' cd -P -- "${_root}"
}

_identity_repo_root() {
  (_identity_cd_root "${1:-}" && pwd -P)
}

isaac_checkout_slug() (
  _identity_cd_root "${1:-}" || return 1
  local _hash
  _hash="$(printf '%s\n' "${PWD}" | sha256sum | cut -c1-12)" || return 1
  printf 'isaac-%s\n' "${_hash}"
)

isaac_isolate_checkout() (
  _identity_cd_root "${1:-}" || return 1
  if ! command -v just >/dev/null; then
    printf '[checkout_identity] ERROR: just is required to run just setup slug.\n' >&2
    return 127
  fi
  just setup slug
)

_identity_load() {
  local _env="${1}/.env.generated"
  _id_image=""
  _id_project=""
  _id_hub=""
  [[ -f "${_env}" ]] || return 1
  local _line
  while IFS= read -r _line || [[ -n "${_line}" ]]; do
    case "${_line}" in
      IMAGE_NAME=*) _id_image="${_line#IMAGE_NAME=}" ;;
      PROJECT_NAME=*) _id_project="${_line#PROJECT_NAME=}" ;;
      DOCKER_HUB_USER=*) _id_hub="${_line#DOCKER_HUB_USER=}" ;;
    esac
  done < "${_env}"
  _id_hub="${_id_hub:-local}"
  return 0
}

isaac_identity_guard() {
  local _verb="${1:?guard: missing verb (build|run|stop)}"
  local _root
  _root="$(_identity_repo_root "${2:-}")"
  _identity_load "${_root}" || return 0

  local _shared_project="${_id_hub}-${_ISAAC_SHARED_IMAGE}"
  local _what=""
  case "${_verb}" in
    build)
      if [[ "${_id_image}" == "${_ISAAC_SHARED_IMAGE}" ]]; then
        _what="image tag ${_id_hub}/${_ISAAC_SHARED_IMAGE}:<stage>"
      fi
      ;;
    run|stop)
      if [[ "${_id_project:-${_id_hub}-${_id_image}}" == "${_shared_project}" ]]; then
        _what="compose project ${_shared_project}"
      fi
      ;;
    *)
      printf '[checkout_identity] ERROR: unknown verb "%s" (build|run|stop)\n' \
        "${_verb}" >&2
      return 2
      ;;
  esac
  [[ -z "${_what}" ]] && return 0

  if [[ "${ISAAC_ALLOW_SHARED_IDENTITY:-0}" == "1" ]]; then
    printf '[checkout_identity] WARN: %s on the shared %s (ISAAC_ALLOW_SHARED_IDENTITY=1). Other checkouts on this host share it.\n' \
      "${_verb}" "${_what}" >&2
    return 0
  fi
  {
    printf '[checkout_identity] ERROR: refusing to %s: this checkout uses the shared %s.\n' \
      "${_verb}" "${_what}"
    printf '  Every checkout of this repo on this host resolves the same name, so\n'
    printf '  this %s could delete another checkout'"'"'s image or remove its containers\n' \
      "${_verb}"
    printf '  (base#1550, base#1551).\n'
    printf '  Fix, once per checkout:\n'
    printf '    just setup slug\n'
    printf '  To proceed on the shared name anyway:\n'
    printf '    ISAAC_ALLOW_SHARED_IDENTITY=1 just docker %s ...\n' "${_verb}"
  } >&2
  return 3
}

isaac_identity_show() {
  local _root
  _root="$(_identity_repo_root "${1:-}")"
  if ! _identity_load "${_root}"; then
    printf 'no .env.generated yet; run ./script/setup.sh apply\n'
    return 0
  fi
  printf 'image:   %s/%s:<stage>\n' "${_id_hub}" "${_id_image}"
  printf 'project: %s\n' "${_id_project}"
}

_identity_main() {
  local _cmd="${1:-}"
  shift || true
  case "${_cmd}" in
    slug) isaac_checkout_slug "${1:-}" ;;
    isolate) isaac_isolate_checkout "${1:-}" ;;
    guard) isaac_identity_guard "${1:-}" "${2:-}" ;;
    show) isaac_identity_show "${1:-}" ;;
    -h|--help|"")
      cat <<'USAGE'
Usage:
  checkout_identity.sh slug    [REPO_ROOT]   print this checkout's name
  checkout_identity.sh isolate [REPO_ROOT]   run just setup slug
  checkout_identity.sh guard <build|run|stop> [REPO_ROOT]
  checkout_identity.sh show    [REPO_ROOT]   print the resolved identity

REPO_ROOT defaults to $FILE_PATH (set by the base wrappers), then to the
repo this script lives in.

Opt-out: ISAAC_ALLOW_SHARED_IDENTITY=1 lets build/run/stop proceed on the shared image and project names.
USAGE
      [[ -n "${_cmd}" ]]
      ;;
    *)
      printf 'checkout_identity.sh: unknown command "%s" (see --help)\n' "${_cmd}" >&2
      return 2
      ;;
  esac
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  _identity_main "$@"
fi
