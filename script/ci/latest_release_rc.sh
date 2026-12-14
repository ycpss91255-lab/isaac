#!/usr/bin/env bash
set -euo pipefail

version=${1:?expected a formal release tag}
rc_number=$(
  git tag --list "${version}-rc[0-9]*" |
    sed -nE 's/^[^-]+-rc([0-9]+)$/\1/p' |
    LC_ALL=C sort -n |
    tail -n 1
)
if [[ -z $rc_number ]]; then
  echo "No RC tag found for ${version}" >&2
  exit 1
fi
echo "${version}-rc${rc_number}"
