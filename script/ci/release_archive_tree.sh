#!/usr/bin/env bash
set -euo pipefail

destination=${1:?usage: release_archive_tree.sh DESTINATION}
release_files=(justfile setup.toml setup.isaac_sample.toml config models/.gitkeep framework test LICENSE CONTRIBUTING.md .github .dockerignore)
for path in "${release_files[@]}"; do
  if [[ ! -e "$path" ]]; then
    echo "Missing release input: $path" >&2
    exit 1
  fi
done

RELEASE_EXTRA_FILES="${release_files[*]}" \
  bash .base/script/ci/release-archive.sh .base/script/ci/release/archive.manifest "$destination"
