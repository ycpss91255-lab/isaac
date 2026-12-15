#!/usr/bin/env bash
set -euo pipefail

container="${1:?missing viewer container}"
host="${2:?missing viewer host}"
port="${3:?missing viewer port}"
timeout_seconds="${4:?missing startup timeout}"

deadline=$((SECONDS + timeout_seconds))
listener='Accepting connections at http://[^/[:space:]]+:([0-9]+)'
while (( (remaining = deadline - SECONDS) > 0 )); do
  if logs="$(timeout "${remaining}s" docker logs "${container}" 2>&1)" && [[ "${logs}" =~ ${listener} ]]; then
    if [[ "${BASH_REMATCH[1]}" != "${port}" ]]; then
      printf 'Viewer listened on %s, expected configured serve_port %s. Run just stream check and change [stream] serve_port in config/config.local.toml.\n' "${BASH_REMATCH[1]}" "${port}" >&2
      exit 1
    fi
    printf 'Viewer: http://%s:%s\n' "${host}" "${port}"
    exit 0
  fi
  if (( SECONDS < deadline )); then sleep 1; fi
done

printf 'Timed out after %ss waiting for the viewer URL from docker logs %s\n' "${timeout_seconds}" "${container}" >&2
exit 1
