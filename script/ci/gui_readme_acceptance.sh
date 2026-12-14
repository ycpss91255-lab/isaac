#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
root="$PWD"
project="isaac-gui-readme-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
sidecar="cc-${project}-xvfb"
artifacts="$root/artifacts/gui-readme-acceptance"
# Docker bind mounts must use paths shared by the runner and the host daemon.
scratch=$(mktemp -d "$root/.gui-readme-acceptance.XXXXXXXX")
# Setup mounts the nearest *_ws directory at ~/work. Make that the bundle,
# even when the runner's checkout already lives under another *_ws.
bundle="$scratch/isaac_ws"
checkout_configured=false
sidecar_started=false

remove_sidecar() {
  local status=0
  docker stop "$sidecar" > /dev/null || status=1
  docker logs "$sidecar" > "$artifacts/xvfb.log" 2>&1 || status=1
  docker rm -f "$sidecar" || return 1
  sidecar_started=false
  return "$status"
}

cleanup() {
  local result=$? cleanup_status=0 remaining
  trap '' INT TERM
  if [[ "$sidecar_started" == true ]]; then
    remove_sidecar || cleanup_status=1
  fi
  if [[ "$checkout_configured" == true ]]; then
    (cd "$bundle" && just docker stop) || cleanup_status=1
  fi
  remaining=$(docker ps -aq --filter "label=com.docker.compose.project=$project") || cleanup_status=1
  if [[ -n "$remaining" ]]; then
    printf 'Containers left in %s:\n%s\n' "$project" "$remaining" >&2
    cleanup_status=1
  fi
  if [[ -d "$bundle/isaac-sim/kit/logs" ]]; then
    cp -R "$bundle/isaac-sim/kit/logs/." "$artifacts/kit" || cleanup_status=1
  fi
  rm -rf -- "$scratch" || cleanup_status=1
  if (( result )); then
    exit "$result"
  fi
  exit "$cleanup_status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p "$artifacts"
bash script/ci/release_archive_tree.sh "$scratch/source/isaac"
tar -czf "$scratch/isaac.tar.gz" -C "$scratch/source" isaac
mkdir "$bundle"
tar -xzf "$scratch/isaac.tar.gz" --strip-components=1 -C "$bundle"

cd "$bundle"
version=$(./.base/dist/script/base/just-version.sh)
curl --proto '=https' --tlsv1.2 -sSf https://just.systems/install.sh |
  bash -s -- --to "$scratch/bin" --tag "$version"
export PATH="$scratch/bin:$PATH"
just setup slug
just docker setup set --local project.name "$project"
just docker setup set --local deploy.gpu_mode force

mapfile -t desktop < <(sed -n '/^## Desktop GUI$/,/^## /{ /^just docker /p; }' README.md)
if [[ ${#desktop[@]} != 3 || ${desktop[0]:-} != 'just docker build -t gui' ||
      ${desktop[1]:-} != 'just docker run -t gui -d' ||
      ${desktop[2]:-} != 'just docker exec -t gui /isaac-sim/isaac-sim.sh' ]]; then
  echo 'Missing or changed Desktop GUI command in the bundled README.md' >&2
  exit 1
fi

unset WAYLAND_DISPLAY
export DISPLAY=":$((100 + RANDOM))"
export XAUTHORITY="$scratch/Xauthority"
install -m 644 /dev/null "$XAUTHORITY"
cat > "$scratch/start-xvfb.sh" <<'XVFB'
set -eu
apt-get -qq update
apt-get -qq install -y --no-install-recommends xvfb xauth x11-utils imagemagick
# Use a FamilyWild cookie so the GUI container can use it under its own hostname.
touch /tmp/server.auth /tmp/client.auth
xauth -f /tmp/server.auth add "$DISPLAY" . "$(mcookie)"
xauth -f /tmp/server.auth nlist "$DISPLAY" | sed 's/^..../ffff/' | xauth -f /tmp/client.auth nmerge -
test -s /tmp/client.auth
cat /tmp/client.auth > /auth
exec "$@"
XVFB
sidecar_started=true
docker run -d --name "$sidecar" --label "com.docker.compose.project=$project" \
  -v /tmp/.X11-unix:/tmp/.X11-unix -v "$XAUTHORITY:/auth" -e DISPLAY \
  -v "$scratch/start-xvfb.sh:/start-xvfb.sh:ro" -e XAUTHORITY=/auth \
  debian:bookworm-slim sh /start-xvfb.sh Xvfb "$DISPLAY" \
  -screen 0 1920x1080x24 +extension GLX -noreset -nolisten tcp -auth /auth
docker exec "$sidecar" timeout 300 sh -ec '
  until xdpyinfo -queryExtensions 2>/dev/null | grep -wq GLX; do sleep 1; done'

just docker setup apply | tee "$artifacts/setup-display.log"
checkout_configured=true
grep -Fx 'SETUP_GUI_DETECTED=true' .env.generated
bash -c "${desktop[0]}"
bash -c "${desktop[1]}"
bash -c "${desktop[2]}" > "$artifacts/desktop.log" 2>&1 &
desktop_pid=$!

# The README launcher is interactive. Wait for its X11 window and release
# its GPU memory before starting the probe's independent Kit session.
docker exec "$sidecar" timeout 600 sh -ec '
  until xwininfo -root -tree | grep -qi "Isaac Sim"; do sleep 1; done'
# Kit maps its window before it has painted the desktop.
# shellcheck disable=SC2016
just docker exec -T -t gui timeout 600 sh -ec \
  'until grep -rFq "Isaac Sim Full App is loaded." "$HOME/.nvidia-omniverse/logs/Kit"; do sleep 1; done'
docker exec "$sidecar" import -window root png:- > "$artifacts/window.png"
docker compose --env-file .env.generated restart -t 10 gui
launch_status=0
wait "$desktop_pid" || launch_status=$?
if (( launch_status != 0 && launch_status != 137 && launch_status != 143 )); then
  exit "$launch_status"
fi

just docker exec -T -t gui timeout -k 10 900 /isaac-sim/python.sh \
  test/gui/gui_probe.py /tmp/ready.json /tmp/stage.json Create/Shape/Cube \
  > "$artifacts/probe.log" 2>&1
just docker exec -T -t gui python3 - <<'PYTHON' | tee -a "$artifacts/probe.log"
import json
from pathlib import Path
stage = json.loads(Path("/tmp/stage.json").read_text())
if "error" in stage:
    raise SystemExit(stage["error"])
ready = json.loads(Path("/tmp/ready.json").read_text())
cubes = set(stage["cube_paths_after"]).difference(stage["prim_paths_before"])
if not cubes:
    raise SystemExit("Create/Shape/Cube produced no new Cube")
print(f"GUI ready in {ready}s, created {sorted(cubes)}")
PYTHON

remove_sidecar
just docker stop
unset DISPLAY XAUTHORITY
just docker setup apply | tee "$artifacts/setup-no-display.log"
grep -Fx 'SETUP_GUI_DETECTED=false' .env.generated
bash -c "${desktop[1]}"
timeout -k 10 300 bash -c "${desktop[2]}" > "$artifacts/no-display.log" 2>&1 &
desktop_pid=$!
# A failed GLFW initialization can leave Kit running without a window.
while kill -0 "$desktop_pid" 2>/dev/null; do
  sleep 1
  if grep -Fq 'GLFW initialization failed' "$artifacts/no-display.log"; then
    break
  fi
done
grep -Fm1 'GLFW initialization failed' "$artifacts/no-display.log"
if kill -0 "$desktop_pid" 2>/dev/null; then
  just docker stop
  checkout_configured=false
  wait "$desktop_pid" || true
elif wait "$desktop_pid"; then
  echo 'The GUI launcher exited successfully without DISPLAY' >&2
  exit 1
fi
