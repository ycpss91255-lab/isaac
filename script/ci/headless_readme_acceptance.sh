#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
root="$PWD"
project="isaac-readme-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
artifacts="$root/artifacts/headless-readme-acceptance"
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
bash script/ci/readme_mount_models.sh "$fixture"
just docker setup set --local environment.env_11 "OMNICLIENT_HUB_MODE=disabled"
just docker setup apply
compose="$scratch/compose.json"
docker compose --env-file .env.generated --profile headless config --format json > "$compose"
jq -e '.services.headless.environment.OMNICLIENT_HUB_MODE == "disabled"' "$compose"

user_name=$(id -un)
model_target="/home/$user_name/models"
ws_path=$(sed -n 's/^WS_PATH=//p' .env.generated)
[[ -n "$ws_path" ]]
python3 - "$compose" "$ws_path" "$user_name" "$fixture" "$model_target" <<'PY'
import json
import sys
from pathlib import Path
from string import Template

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

compose, workspace, user, fixture, model_target = sys.argv[1:]
variables = {"WS_PATH": workspace, "USER_NAME": user}
binds = {
    (volume["source"], volume["target"]): volume
    for volume in json.loads(Path(compose).read_text())["services"]["headless"]["volumes"]
    if volume["type"] == "bind"
}
for volume in tomllib.loads(Path("setup.toml").read_text())["volumes"]:
    pair = tuple(Template(volume[key]).substitute(variables) for key in ("source", "target"))
    if pair not in binds:
        sys.exit(f"Missing headless bind mount: {pair}")
if binds.get((fixture, model_target), {}).get("read_only") is not True:
    sys.exit(f"Missing read-only headless model mount: {fixture} -> {model_target}")
PY

started=true
just docker run -t headless -d
runtime=$(mktemp config/readme-models.XXXXXXXX)
printf '[models]\nsearch_path = ["%s"]\n' "$model_target" > "$runtime"
mounted_usd="$model_target/sample rig.usda"
just docker exec -T -t headless env ISAAC_CONFIG="$runtime" python3 -c '
import sys
from isaac_devkit.config import REPO_ROOT
from isaac_devkit.scene import resolve_model_path
assert str(resolve_model_path("sample rig.usda", REPO_ROOT)) == sys.argv[1]
' "$mounted_usd"
ISAAC_CONFIG="$runtime" python3 script/ci/headless_readme_acceptance.py "$artifacts/mounted.log" "$mounted_usd" --mounted
stop_checkout
