#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
project="isaac-streamreadme-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
label="com.docker.compose.project=$project"
out="$PWD/evidence/830"
. script/owv_image.sh
viewer_image="$OWV_IMAGE"
playwright_version=1.62.1
bin=$(mktemp -d)
session=
launched=
kit_exit=
. script/ci/stream_smoke_lib.sh

cleanup() {
  local result=$?
  if [[ -n "$launched" ]]; then
    (( result == 0 )) || report_kit
    just docker stop || result=1
  fi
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
just docker build -t stream

open_viewer() {
  local log="$out/$1.log" status
  script -qefc 'just run stream --config "$stream_config"' /dev/null > "$log" 2>&1 &
  session=$!
  launched=1
  url=$(python3 script/ci/stream_readme_acceptance.py "$log" "$session" "$serve") || {
    require_kit_alive || true
    return 1
  }
  echo "Viewer: $url"
  require_kit_alive
  status=$(docker run --rm --network host --label "$label" --entrypoint curl "$viewer_image" \
    -sS --max-time 10 -o /dev/null -w '%{http_code}' "$url")
  echo "HTTP $status $url" | tee "$out/$1-http.log"
  [[ "$status" == 200 ]]
  require_kit_alive
}

reap_session() {
  [[ -n "$session" ]] || return 0
  ! kill -0 "$session" 2>/dev/null || return 0
  kit_exit=0
  wait "$session" || kit_exit=$?
  session=
}

report_kit() {
  reap_session
  [[ -z "$kit_exit" ]] || echo "Kit session exit code $kit_exit" >&2
  docker ps -a --filter "label=$label" --format 'container {{.Names}}: {{.Status}}' >&2 || true
  echo "---- Kit log tail ($out/normal.log) ----" >&2
  tail -n 40 "$out/normal.log" >&2 || true
  echo "---- end Kit log tail ----" >&2
}

require_kit_alive() {
  reap_session
  if [[ -n "$kit_exit" ]]; then
    echo "Kit session exited early with exit code $kit_exit" >&2
    return 1
  fi
  if grep -qE 'address already in use|terminate called' "$out/normal.log"; then
    echo "Kit reported a startup failure" >&2
    return 1
  fi
}

require_own_stream() {
  require_kit_alive
  grep -qF "Started primary stream server on signal port $signal and stream port $media" "$out/normal.log" || {
    echo "Kit log lacks 'Started primary stream server on signal port $signal and stream port $media'" >&2
    return 1
  }
}

stop_session() {
  local remaining
  just docker stop
  remaining=$(docker ps -aq --filter "label=$label")
  [[ -z "$remaining" ]] || { echo "Containers left after stop: $remaining" >&2; return 1; }
  wait "$session" || true
  session=
  launched=
}

export STREAM_PORT_SEED="$project"
ports=$(smoke_host_run --label "$label" -e GITHUB_RUN_ID -e GITHUB_RUN_ATTEMPT -e STREAM_PORT_SEED \
  -v "$PWD/script/ci/visual_e2e:/probe:ro" --entrypoint python3 "$viewer_image" /probe/ports.py)
read -r signal media serve http <<< "$ports"
export stream_config="$bin/stream.toml"
write_stream_override "$stream_config" "$signal" "$media" "$serve" "$http"
just stream check --config "$stream_config"
open_viewer normal
docker run --rm --network host --ipc host --label "$label" --user pwuser -w /tmp \
  -e "BASE_URL=$url" -e OUT_DIR=/out -e VISUAL_E2E_REQUIRE_RED=0 \
  -e "PLAYWRIGHT_VERSION=$playwright_version" -e PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
  -v "$PWD/script/ci/visual_e2e:/probe:ro" -v "$out/browser:/out" \
  "mcr.microsoft.com/playwright:v${playwright_version}-noble" sh -ec 'cp /probe/probe.mjs .
    npm install --prefix /tmp --no-audit --no-fund "playwright@${PLAYWRIGHT_VERSION}"
    exec node probe.mjs'
require_own_stream
stop_session
