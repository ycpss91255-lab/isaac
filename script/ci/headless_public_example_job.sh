#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
# shellcheck source=gpu_job_lib.sh
. script/ci/gpu_job_lib.sh

artifacts="$PWD/artifacts/nova-carter"
mkdir -p "$artifacts"
scratch=$(mktemp -d)
started=false
cleanup() {
  local result=$?
  if [[ "$started" == true ]]; then
    just docker stop || result=1
  fi
  if [[ -d isaac-sim/kit/logs ]]; then
    cp -r isaac-sim/kit/logs "$artifacts/kit" || result=1
  fi
  rm -rf -- "$scratch"
  exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

exec > >(tee "$artifacts/job.log") 2>&1
version=$(./.base/dist/script/base/just-version.sh)
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh |
  bash -s -- --to "$scratch/bin" --tag "$version"
export PATH="$scratch/bin:$PATH"

just setup slug
just docker setup set --local project.name "isaac-nova-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
gpu_job_apply_and_pin_ws_path
just docker build -t headless
started=true
just docker run -t headless -d
python3 script/ci/headless_public_example.py "$artifacts/scene.log"
