#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
. script/ci/stream_smoke_lib.sh
project="isaac-visual-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
source_dir="${PWD}/script/ci/visual_e2e"
out="${PWD}/artifacts/stream-visual-e2e"
log_name="${project}.log"
kit_log="${PWD}/isaac-sim/kit/logs/${log_name}"
viewer="${project}-viewer"
. script/owv_image.sh
viewer_image="${SMOKE_VIEWER_IMAGE:-${OWV_IMAGE}}"
browser="${project}-browser"
playwright_version=1.62.1

compose() {
  docker compose -p "${project}" --env-file .env.generated -f compose.yaml "$@"
}

cleanup() {
  local status=$?
  trap - EXIT
  docker rm -f "${browser}" "${viewer}" >/dev/null 2>&1 || true
  COMPOSE_PROFILES='*' compose down -t 0 --remove-orphans || status=1
  if [[ -f "${kit_log}" ]]; then
    cp "${kit_log}" "${out}/kit.log" || status=1
  fi
  if [[ -n "${env_backup:-}" ]]; then
    cp "${env_backup}" .env.generated || status=1
    rm -f "${env_backup}"
  fi
  [[ -z "${stream_config:-}" ]] || rm -f "${stream_config}"
  exit "${status}"
}

smoke_alive() {
  [[ "$(docker inspect -f '{{.State.Running}} {{.RestartCount}}' "${cid}")" == 'true 0' ]]
}

mkdir -p "${out}"
find "${out}" -mindepth 1 -delete
printf '{"sha":"%s","run_id":"%s","run_attempt":"%s"}\n' \
  "${GITHUB_SHA:?}" "${GITHUB_RUN_ID}" "${GITHUB_RUN_ATTEMPT}" > "${out}/attestation.json"
chmod a+rwx "${out}"
export STREAM_PORT_SEED="${project}"
ports="$(smoke_host_run -e GITHUB_RUN_ID -e GITHUB_RUN_ATTEMPT -e STREAM_PORT_SEED \
  -v "${source_dir}:/probe:ro" --entrypoint python3 "${viewer_image}" /probe/ports.py)"
read -r signal media serve http <<< "${ports}"
echo "Starting ${project} with signal=${signal} media=${media} viewer=${serve}"
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

env_backup="$(mktemp)"
cp .env.generated "${env_backup}"
sed -i "s|^PROJECT_NAME=.*|PROJECT_NAME=${project}|" .env.generated

stream_config=$(mktemp .stream-visual.XXXXXXXX.toml)
write_stream_override "$stream_config" "$signal" "$media" "$serve" "$http"
ISAAC_CONFIG="$stream_config" ISAAC_SKIP_STREAM_POST_RUN=1 ./script/run.sh -t stream -d
cid="$(compose ps -q stream)"
[[ -n "${cid}" ]] || { echo "Stream container missing" >&2; exit 1; }
docker cp "${source_dir}/scene/min_scene.py" "${cid}:/tmp/min_scene.py"
docker exec -d "${cid}" sh -c 'exec "$@" > "$0" 2>&1' \
  "/isaac-sim/kit/logs/${log_name}" /usr/local/bin/runheadless-host-config.sh \
  --config "$stream_config" --exec /tmp/min_scene.py
smoke_wait_for "${kit_log}" "${SMOKE_TIMEOUT:-600}" "${SMOKE_POLL:-5}" \
  'Started primary stream server' 'App is loaded.' '[SBF] scene ready'

printf -v viewer_host '%d.%d.%d.%d' 127 0 0 1
url="http://${viewer_host}:${serve}"
docker run -d --rm --name "${viewer}" --network host \
  -e VIEWER_UI_MODE=stream-only -e "SIGNALING_SERVER=${viewer_host}" \
  -e "SIGNALING_PORT=${signal}" -e "MEDIA_PORT=${media}" -e "SERVE_PORT=${serve}" \
  "${viewer_image}"
deadline=$((SECONDS + 60))
until smoke_host_http_ok "${url}"; do
  (( SECONDS < deadline )) || { echo "Viewer timed out" >&2; exit 1; }
  sleep 1
done

docker run --rm --name "${browser}" --network host --ipc host --user pwuser -w /tmp \
  -e "BASE_URL=${url}" -e OUT_DIR=/out -e "PLAYWRIGHT_VERSION=${playwright_version}" \
  -e "VISUAL_E2E_TOTAL_TIMEOUT_S=${VISUAL_E2E_TOTAL_TIMEOUT_S:-420}" \
  -e PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 -v "${source_dir}:/probe:ro" -v "${out}:/out" \
  "mcr.microsoft.com/playwright:v${playwright_version}-noble" sh -ec 'cp /probe/probe.mjs .
    npm install --prefix /tmp --no-audit --no-fund "playwright@${PLAYWRIGHT_VERSION}"
    exec node probe.mjs' &
wait "$!"
smoke_alive
