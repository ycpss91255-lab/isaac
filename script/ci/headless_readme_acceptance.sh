#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
root="$PWD"
project="isaac-readme-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
artifacts="$root/artifacts/headless-readme-acceptance"
# Docker resolves bind mounts on the host, which shares the runner workspace.
scratch=$(mktemp -d "$root/.readme-acceptance.XXXXXXXX")
bundle="$scratch/isaac"
started=false

cleanup() {
  local result=$?
  if [[ "$started" == true ]]; then
    (cd "$bundle" && just docker stop) || result=1
  fi
  if [[ -d "$bundle/isaac-sim/kit/logs" ]]; then
    cp -r "$bundle/isaac-sim/kit/logs" "$artifacts/kit" || result=1
  fi
  rm -rf -- "$scratch"
  exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p "$artifacts"
bash script/ci/release_archive_tree.sh "$scratch/source/isaac"
tar -czf "$scratch/isaac.tar.gz" -C "$scratch/source" isaac
tar -xzf "$scratch/isaac.tar.gz" -C "$scratch"

cd "$bundle"
version=$(./.base/dist/script/base/just-version.sh)
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh |
  bash -s -- --to "$scratch/bin" --tag "$version"
export PATH="$scratch/bin:$PATH"
just setup slug
just docker setup set --local project.name "$project"
just docker setup set --local deploy.gpu_mode force
just docker setup apply
just docker build -t headless
started=true
just docker run -t headless -d

bundled_usd=$(sed -n 's|^just run scene \(/isaac-sim/[^ ]*\.usda\)$|\1|p' README.md)
[[ -n "$bundled_usd" ]]
python3 script/ci/headless_readme_acceptance.py "$artifacts/bundled.log" "$bundled_usd"
[[ -n "$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=headless)" ]]
python3 script/ci/headless_readme_acceptance.py "$artifacts/replay.log" "$bundled_usd"

stop_checkout() {
  just docker stop
  started=false
  [[ -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")" ]]
}
stop_checkout

fixture="$bundle/test/fixtures/readme-models"
just docker setup add --local volumes.mount "$fixture:/models:ro"
just docker setup set --local environment.env_10 "MODEL_PATH=/models"
just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"
just docker setup apply
docker compose --env-file .env.generated --profile headless config --format json |
  jq -e '.services.headless.environment | to_entries | any(.key=="OMNICLIENT_HUB_MODE" and .value=="disabled")'
docker compose --env-file .env.generated --profile headless config --format json |
  jq -e --arg source "$fixture" '.services.headless.volumes | any(.source == $source and .target == "/models" and .read_only == true)'
started=true
just docker run -t headless -d
python3 script/ci/headless_readme_acceptance.py "$artifacts/mounted.log" "/models/sample rig.usda" --mounted
stop_checkout
