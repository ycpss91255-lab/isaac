#!/usr/bin/env bash
set -euo pipefail

container="${1:?missing viewer container}"
host="${2:?missing viewer host}"
timeout_seconds="${VIEWER_URL_TIMEOUT:-60}"
if [[ ! "${timeout_seconds}" =~ ^(0|[1-9][0-9]*)$ ]]; then
  printf 'Invalid VIEWER_URL_TIMEOUT: %s (expected whole seconds)\n' "${timeout_seconds}" >&2
  exit 2
fi

deadline=$((SECONDS + timeout_seconds))
listener='Accepting connections at http://[^/[:space:]]+:([0-9]+)'
while (( (remaining = deadline - SECONDS) > 0 )); do
  if logs="$(timeout "${remaining}s" docker logs "${container}" 2>&1)" && [[ "${logs}" =~ ${listener} ]]; then
    printf 'Viewer: http://%s:%s\n' "${host}" "${BASH_REMATCH[1]}"
    exit 0
  fi
  if (( SECONDS < deadline )); then sleep 1; fi
done

printf 'Timed out after %ss waiting for the viewer URL from docker logs %s\n' "${timeout_seconds}" "${container}" >&2
exit 1
