#!/usr/bin/env bash
set -euo pipefail

readonly VALID_GROUPS=" core gui stream headless docs "

filter=""
IFS=',' read -r -a skip <<<"${BATS_SKIP_GROUPS:-}"
for group in "${skip[@]}"; do
  group="${group//[[:space:]]/}"
  [[ -z "${group}" ]] && continue
  if [[ "${VALID_GROUPS}" != *" ${group} "* ]]; then
    echo "error: unknown group '${group}' in BATS_SKIP_GROUPS" \
      "(valid:${VALID_GROUPS})" >&2
    exit 2
  fi
  filter+="${filter:+,}!${group}"
done

if [[ -n "${filter}" ]]; then
  echo "run_bats: skipping groups ${BATS_SKIP_GROUPS} (--filter-tags '${filter}')" >&2
  exec bats --filter-tags "${filter}" "$@"
fi
exec bats "$@"
