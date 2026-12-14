#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
root="$PWD"
project="isaac-readme-just-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
artifacts="$root/artifacts/headless-just-commands"
scratch=$(mktemp -d "$root/.just-acceptance.XXXXXXXX")
bundle="$scratch/isaac"
started=false
http_pid=''

cleanup() {
  local result=$?
  if [[ "$started" == true ]]; then
    (
      cd "$bundle" || exit
      just docker stop
    ) || result=1
  fi
  if [[ -n "$http_pid" ]]; then
    kill "$http_pid" 2>/dev/null || true
    wait "$http_pid" || true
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

mkdir -p "$artifacts" "$scratch/bin"
bash script/ci/release_archive_tree.sh "$bundle"
cd "$bundle"
version=$(./.base/dist/script/base/just-version.sh)
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh |
  bash -s -- --to "$scratch/bin" --tag "$version"
export PATH="$scratch/bin:$PATH"
just setup slug
just docker setup set --local project.name "$project"
just docker setup set --local deploy.gpu_mode force
just docker setup apply

usd=$(sed -n 's|^just run scene \(/isaac-sim/[^ ]*\.usda\)$|\1|p' README.md)
[[ -n "$usd" ]]
[[ -z "$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=headless)" ]]
if just run scene "$usd" >"$artifacts/no-container.log" 2>&1; then
  echo 'Expected the scene command to fail without a headless service.' >&2
  exit 1
fi
grep -F "Service 'headless'" "$artifacts/no-container.log" | grep -F 'is not running'

just docker build -t headless
started=true
just docker run -t headless -d

# Serve on the container's loopback so the scene can reach it even on a containerized runner.
: >"$artifacts/http.log"
just docker exec -T -t headless env PYTHONUNBUFFERED=1 bash -s >"$artifacts/http.log" 2>&1 <<'HTTP' &
python3 -m http.server --bind 127.0.0.1 --directory test/fixtures/readme-models 0
HTTP
http_pid=$!
deadline=$((SECONDS + 30))
while :; do
  http_port=$(sed -n 's/^Serving HTTP on 127\.0\.0\.1 port \([0-9][0-9]*\) .*/\1/p' "$artifacts/http.log")
  [[ -n "$http_port" ]] && break
  if ! kill -0 "$http_pid" 2>/dev/null || (( SECONDS >= deadline )); then
    cat "$artifacts/http.log" >&2
    echo 'The USD fixture server did not start.' >&2
    exit 1
  fi
  sleep 0.2
done

remote_url="http://127.0.0.1:$http_port/sample%20rig.usda"
python3 "$root/script/ci/headless_readme_acceptance.py" "$artifacts/remote.log" "$remote_url" -- just run scene "$remote_url"
grep -F "usd=$remote_url defaultPrim=/MountedFixture " "$artifacts/remote.log" | grep -F 'playing=True'

unreachable_url="${remote_url%.usda}-missing.usda"
if just run scene "$unreachable_url" >"$artifacts/unreachable.log" 2>&1; then
  echo 'Expected the scene command to fail for the missing remote USD.' >&2
  exit 1
fi
grep -F "open_stage failed for $unreachable_url" "$artifacts/unreachable.log"

just run scene "$usd" --driver test/fixtures/headless_just_driver.py 2>&1 | tee "$artifacts/driver.log"
grep -Fx "[headless_just_driver] usd=$usd" "$artifacts/driver.log"

just docker build -t stream -vv >"$artifacts/build.log" 2>&1
grep -E '^\++ (bash( -[^ ]+)* |source |\. )?[^ ]*script/hooks/pre/build\.sh( |$)' "$artifacts/build.log"

# The headless service already shares the Docker host network with the viewer.
just docker exec -T -t headless python3 - >"$scratch/viewer-port" <<'PY'
import socket

with socket.socket() as sock:
    sock.bind(("0.0.0.0", 0))
    print(sock.getsockname()[1])
PY
read -r serve_port <"$scratch/viewer-port"
printf 'livestream:\n  ports:\n    serve: %s\n' "$serve_port" >config/host.yaml

just docker run -t stream -d -vv >"$artifacts/run.log" 2>&1
grep -E '^\++ (bash( -[^ ]+)* |source |\. )?[^ ]*script/hooks/pre/run\.sh( |$)' "$artifacts/run.log"
grep -E '^\++ (bash( -[^ ]+)* |source |\. )?[^ ]*script/hooks/post/run\.sh( |$)' "$artifacts/run.log"
viewer=$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter name=-owv)
[[ -n "$viewer" ]]

just docker stop -vv >"$artifacts/stop.log" 2>&1
grep -E '^\++ (bash( -[^ ]+)* |source |\. )?[^ ]*script/hooks/pre/stop\.sh( |$)' "$artifacts/stop.log"
grep -E '^\++ (bash( -[^ ]+)* |source |\. )?[^ ]*script/hooks/post/stop\.sh( |$)' "$artifacts/stop.log"
remaining=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
[[ -z "$remaining" ]]
started=false
