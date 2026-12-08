#!/usr/bin/env bash

_hy_block_scalar() {
  local file="$1"
  shift
  [ -f "${file}" ] || return 0
  awk -v path="$*" '
    BEGIN {
      count = split(path, keys, " ")
      comment = (path == "network public_ip" || path ~ /^livestream ports /) ? "#.*$" : "[[:space:]]+#.*$"
    }
    /^[[:space:]]*(#|$)/ { next }
    {
      indent = match($0, /[^[:space:]]/) - 1
      if (found && indent <= indents[depth]) exit
      if (!found) {
        while (depth && indent <= indents[depth]) depth--
        indents[++depth] = indent
        sub(/^[[:space:]]*/, "")
        matches[depth] = (depth == 1 || matches[depth - 1]) && index($0, keys[depth] ":") == 1
        if (!matches[depth]) next
        $0 = substr($0, length(keys[depth]) + 2)
        if (depth < count) {
          matches[depth] = ($0 ~ /^[[:space:]]*(#.*)?$/)
          next
        }
        found = 1
      }
      sub(comment, "")
      gsub(/^[[:space:]]+|[[:space:]]+$/, "")
      if (length($0)) value = value (length(value) ? "\n" : "") $0
    }
    END {
      if (!found) exit
      if (value ~ /^".*"$/ || value ~ /^\047.*\047$/) value = substr(value, 2, length(value) - 2)
      print value
    }
  ' "${file}"
}

_hy_has_key() {
  _hy_block_scalar "$@" | grep -q "^"
}

resolve_public_ip() {
  local file="$1" val
  [ -f "${file}" ] || return 0
  val="$(_hy_block_scalar "${file}" network public_ip)" || return 1
  if [ -z "${val}" ]; then
    if _hy_has_key "${file}" network public_ip; then
      printf '[host.yaml] WARN: public_ip present but empty/unparseable in %s; remote browser access disabled (localhost only).\n' \
        "${file}" >&2
    fi
    return 0
  fi
  if [[ ! "${val}" =~ ^[A-Za-z0-9.-]+$ ]]; then
    printf '[host.yaml] ERROR: invalid public_ip %s in %s (expected IPv4 / hostname chars A-Za-z0-9.-).\n' \
      "'${val}'" "${file}" >&2
    return 1
  fi
  printf '%s' "${val}"
}

resolve_port() {
  local file="$1" key="$2" val
  [ -f "${file}" ] || return 0
  val="$(_hy_block_scalar "${file}" livestream ports "${key}")" || return 1
  [ -n "${val}" ] || return 0
  if [[ ! "${val}" =~ ^[0-9]{1,5}$ || "${val}" == 0* ]] || (( val > 65535 )); then
    printf '[host.yaml] ERROR: invalid %s port %s in %s (expected an integer 1..65535 without leading zeros).\n' \
      "${key}" "'${val}'" "${file}" >&2
    return 1
  fi
  printf '%s' "${val}"
}

resolve_viewer_url() {
  local host port
  host="$(resolve_public_ip "$1")" || return 1
  port="$(resolve_port "$1" serve)" || return 1
  printf 'http://%s:%s\n' "${host:-localhost}" "${port:-5173}"
}

resolve_stream_ui() {
  local file="$1" value
  value="$(_hy_block_scalar "${file}" livestream ui)" || return 1
  case "${value}" in
    ''|scene|ui) printf '%s' "${value}" ;;
    *)
      printf '[host.yaml] ERROR: invalid livestream.ui %s in %s (expected scene, ui).\n' \
        "'${value}'" "${file}" >&2
      return 1 ;;
  esac
}

resolve_physics_engine() {
  local file="$1" value
  value="$(_hy_block_scalar "${file}" physics_engine)" || return 1
  case "${value}" in
    ''|physx|newton) printf '%s' "${value}" ;;
    *)
      printf '[host.yaml] ERROR: invalid physics_engine %s in %s (expected physx, newton).\n' \
        "'${value}'" "${file}" >&2
      return 1 ;;
  esac
}
