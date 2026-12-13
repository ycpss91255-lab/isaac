#!/usr/bin/env bash
set -euo pipefail

archive_name=${1:?usage: release_archives.sh ARCHIVE_NAME full|formal}
lane=${2:?usage: release_archives.sh ARCHIVE_NAME full|formal}
[[ "$archive_name" =~ ^docker-v[0-9]+\.[0-9]+\.[0-9]+(-rc[0-9]+)?$ ]]
[[ "$lane" == full || "$lane" == formal ]]

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
bash script/ci/release_archive_tree.sh "$scratch/$archive_name"

tar -czf "$scratch/$archive_name.tar.gz" -C "$scratch" "$archive_name"
# The script wrappers resolve paths relative to their symlink targets.
(cd "$scratch" && zip -qry "$archive_name.zip" "$archive_name")

version=$(./.base/dist/script/base/just-version.sh)
mkdir "$scratch/bin"
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh |
  bash -s -- --to "$scratch/bin" --tag "$version"
export PATH="$scratch/bin:$PATH"

for format in tar.gz zip; do
  mkdir "$scratch/$format"
  if [[ "$format" == tar.gz ]]; then
    tar -xzf "$scratch/$archive_name.tar.gz" -C "$scratch/$format"
  else
    unzip -q "$scratch/$archive_name.zip" -d "$scratch/$format"
  fi
  (
    cd "$scratch/$format/$archive_name"
    just setup slug
    just docker setup apply
    project=$(./script/checkout_identity.sh slug .)
    docker compose --env-file .env.generated --profile headless config --format json |
      jq -e --arg project "$project" '.name == $project and .services.headless.build.target == "headless"'
    if [[ "$lane" == full ]]; then
      just docker build -t headless
    fi
  )
done

mv -- "$scratch/$archive_name.tar.gz" "$scratch/$archive_name.zip" .
