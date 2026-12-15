#!/usr/bin/env bash
set -euo pipefail

repo_root="${FILE_PATH:-$(pwd -P)}"
lib="${ISAAC_IDENTITY_LIB:-${repo_root}/script/checkout_identity.sh}"
bash "${lib}" guard run "${repo_root}"

merged_kv() {
  # shellcheck source=/dev/null
  source "${repo_root}/.base/dist/script/docker/lib/toml_bridge.sh" || return 1
  toml_bridge_merge --kv "$@"
}

check_operator_volumes() {
  local repo_conf="${repo_root}/setup.toml"
  local operator_conf="${repo_root}/setup.local.toml"
  [[ -f "${repo_conf}" && -f "${operator_conf}" ]] || return 0

  local repo_kv effective_kv
  if ! repo_kv="$(merged_kv "${repo_conf}")" ||
     ! effective_kv="$(merged_kv "${repo_conf}" "${operator_conf}")"; then
    printf '[run] WARNING: could not check setup.local.toml volume coverage.\n' >&2
    return 0
  fi

  awk -F '\t' '
    $1 == "volumes" && $2 ~ /^mount_[0-9]+$/ && $3 != "" {
      split($3, fields, ":")
      mount = fields[1] ":" fields[2]
      if (FILENAME == ARGV[1]) {
        covered[mount] = 1
      } else if (!(mount in covered)) {
        if (!warned++)
          print "[run] WARNING: setup.local.toml is missing these mounts from setup.toml:"
        print "  " $3
      }
    }
  ' <(printf '%s\n' "${effective_kv}") <(printf '%s\n' "${repo_kv}") >&2
}

selected_stage_section() {
  local target=devel
  while (( $# )); do
    case "$1" in
      -t|--target) target="$2"; shift 2 ;;
      --target=*) target="${1#*=}"; shift ;;
      -C|--chdir|--gui|--lang) shift 2 ;;
      -d|--detach|-s|--setup|--gui=*|--no-x11-cookie|--build|--no-rm|\
      --dry-run|-v|--verbose|-vv|--very-verbose) shift ;;
      *) break ;;
    esac
  done

  case "${target}" in
    devel) return 0 ;;
    test) target=devel-test ;;
  esac
  printf 'stage:%s\n' "${target}"
}

check_bind_sources() {
  local stage_section="$1"
  local effective_kv
  if ! effective_kv="$(merged_kv "${repo_root}/setup.toml" "${repo_root}/setup.local.toml")"; then
    printf '[run] WARNING: could not check bind-mount sources.\n' >&2
    return 0
  fi

  local -A env_values=()
  local line
  if [[ -f "${repo_root}/.env.generated" ]]; then
    while IFS= read -r line || [[ -n "${line}" ]]; do
      if [[ "${line}" =~ ^([a-zA-Z_][a-zA-Z0-9_]*)= ]]; then
        env_values[${BASH_REMATCH[1]}]="${line#*=}"
      fi
    done < "${repo_root}/.env.generated"
  fi

  local -a missing=()
  local section key mount rest path token name
  local variable_re='\$\{([a-zA-Z_][a-zA-Z0-9_]*)\}'
  local unresolved_re='\$[a-zA-Z_{]'
  while IFS=$'\t' read -r section key mount; do
    if [[ "${section}" == "${stage_section}" ]]; then
      [[ "${key}" == volumes.* ]] || continue
      key="${key#volumes.}"
    else
      [[ "${section}" == volumes ]] || continue
    fi
    [[ "${key}" =~ ^mount_[0-9]+$ && "${mount}" == *:* ]] || continue
    rest="${mount%%:*}"
    path=''
    while [[ "${rest}" =~ ${variable_re} ]]; do
      token="${BASH_REMATCH[0]}"
      name="${BASH_REMATCH[1]}"
      [[ -v "env_values[${name}]" ]] || continue 2
      path+="${rest%%"${token}"*}${env_values[${name}]}"
      rest="${rest#*"${token}"}"
    done
    path+="${rest}"
    [[ "${path}" =~ ${unresolved_re} ]] && continue
    case "${path}" in
      /*) ;;
      \~/*) path="${HOME}/${path#*/}" ;;
      .|..|*/*) path="${repo_root}/${path#./}" ;;
      *) continue ;;
    esac
    [[ -e "${path}" ]] || missing+=("${path}")
  done <<< "${effective_kv}"

  (( ${#missing[@]} )) || return 0
  {
    printf '%s\n' '[run] ERROR: bind-mount source does not exist (docker would create it as root):'
    printf '  %s\n' "${missing[@]}"
    printf '  mkdir -p'
    printf ' %q' "${missing[@]}"
    printf '\n'
  } >&2
  return 1
}

stage="$(selected_stage_section "$@")"
if [[ "${stage}" == stage:stream ]]; then
  python3 -B "${repo_root}/script/local/stream/settings.py" preflight "$@"
fi
check_operator_volumes

init_dirs="${repo_root}/script/init_isaac_dirs.sh"
if [[ -x "${init_dirs}" ]]; then
  "${init_dirs}" --quiet
fi

check_bind_sources "${stage}"
