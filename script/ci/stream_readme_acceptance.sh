#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
project="isaac-streamreadme-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
label="com.docker.compose.project=$project"
out="$PWD/evidence/830"
viewer_image="${OWV_IMAGE:-ghcr.io/ycpss91255-lab/omniverse_web_viewer:0.3.0}"
playwright_version=1.62.1
bin=$(mktemp -d)
session=
listener=

cleanup() {
  local result=$?
  if [[ -n "$session" ]]; then just docker stop || result=1; fi
  if [[ -n "$listener" ]]; then docker rm -f "$listener" || result=1; fi
  rm -rf -- "$bin"
  exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p "$out/browser"
chmod a+rwx "$out/browser"
version=$(./.base/dist/script/base/just-version.sh)
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh |
  bash -s -- --to "$bin" --tag "$version"
export PATH="$bin:$PATH"
just setup slug
just docker setup set --local project.name "$project"
just docker setup set --local deploy.gpu_mode force
just docker setup apply
source script/host_yaml.sh
resolved_port=$(resolve_port config/host.yaml serve) || exit 1
serve_port=${resolved_port:-5173}
if [[ -f config/host.yaml ]]; then host_yaml=present; else host_yaml=absent; fi
# Record where the expected port came from, so a failed run shows it in the artifact.
echo "serve_port=$serve_port host_yaml=$host_yaml host_yaml_serve=${resolved_port:-unset}" |
  tee "$out/serve-port.log"
just docker build -t stream

save_container_logs() {
  local name
  while read -r name; do
    [[ -n "$name" ]] || continue
    docker logs "$name" > "$out/$1-container-$name.log" 2>&1 || true
  done < <(docker ps -a --filter "label=$label" --format '{{.Names}}')
}

open_viewer() {
  local mode=${2:-$1} log="$out/$1.log" status
  # Give the foreground README command a terminal even on a non-interactive runner.
  script -qefc 'just run stream' /dev/null > "$log" 2>&1 &
  session=$!
  url=$(python3 script/ci/stream_readme_acceptance.py "$log" "$session" "$mode" "$serve_port")
  echo "Viewer: $url"
  status=$(docker run --rm --network host --label "$label" --entrypoint curl "$viewer_image" \
    -sS --max-time 10 -o /dev/null -w '%{http_code}' "$url")
  echo "HTTP $status $url" | tee "$out/$1-http.log"
  [[ "$status" == 200 ]]
  kill -0 "$session"
  save_container_logs "$1"
}

stop_session() {
  local remaining
  kill -0 "$session"
  just docker stop
  remaining=$(docker ps -aq --filter "label=$label")
  [[ -z "$remaining" ]] || { echo "Containers left after stop: $remaining" >&2; return 1; }
  wait "$session" || true  # Removing the stream container can interrupt the attached command.
  session=
}

normal_mode=$(python3 script/ci/stream_readme_acceptance.py --normal-launch-mode "$serve_port")
open_viewer normal "$normal_mode"
normal_port=$(python3 -c 'import sys; from urllib.parse import urlsplit; print(urlsplit(sys.argv[1]).port)' "$url")
if [[ "$normal_port" != "$serve_port" ]]; then
  echo "port $serve_port busy on host; normal launch expected to fall back"
fi
docker run --rm --network host --ipc host --label "$label" --user pwuser -w /tmp \
  -e "BASE_URL=$url" -e OUT_DIR=/out -e VISUAL_E2E_REQUIRE_RED=0 \
  -e "PLAYWRIGHT_VERSION=$playwright_version" -e PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
  -v "$PWD/script/ci/visual_e2e:/probe:ro" -v "$out/browser:/out" \
  "mcr.microsoft.com/playwright:v${playwright_version}-noble" sh -ec 'cp /probe/probe.mjs .
    npm install --prefix /tmp --no-audit --no-fund "playwright@${PLAYWRIGHT_VERSION}"
    exec node probe.mjs'
stop_session

if [[ "$normal_port" == "$serve_port" ]]; then
  listener=$(docker run -d --rm --label "$label" -p "127.0.0.1:$serve_port:$serve_port" \
    --entrypoint sleep "$viewer_image" infinity)
fi
open_viewer fallback
if [[ -n "$listener" ]]; then
  docker rm -f "$listener"
  listener=
fi
stop_session
