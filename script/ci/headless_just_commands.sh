#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
root="$PWD"
project="isaac-readme-just-${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
artifacts="$root/artifacts/headless-just-commands"
scratch=$(mktemp -d "$root/.just-acceptance.XXXXXXXX")
bundle="$scratch/isaac"
fixture_label=''
started=false
foreground_pid=''
http_pid=''

cleanup() {
  local result=$?
  local container
  if (( result != 0 )); then
    while IFS= read -r container; do
      docker logs "$container" >"$artifacts/$container.log" 2>&1 || true
    done < <(docker ps -a --filter "label=com.docker.compose.project=$project" --format '{{.Names}}')
  fi
  if [[ -n "$foreground_pid" ]]; then
    kill -KILL -- "-$foreground_pid" 2>/dev/null || true
    wait "$foreground_pid" 2>/dev/null || true
  fi
  if [[ "$started" == true ]]; then
    docker ps -aq --filter "label=com.docker.compose.project=$project" | xargs -r docker rm -f || result=1
    docker network ls -q --filter "label=com.docker.compose.project=$project" | xargs -r docker network rm || result=1
  fi
  if [[ -s "$scratch/decoy.cid" ]]; then
    docker rm -f "$(cat "$scratch/decoy.cid")" || result=1
  fi
  if [[ -n "$fixture_label" ]]; then
    docker network ls -q --filter "label=$fixture_label" | xargs -r docker network rm || result=1
    docker image ls -aq --filter "label=$fixture_label" | xargs -r docker image rm || result=1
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
just docker setup set --local network.mode bridge
just docker setup set --local network.network_name acceptance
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
just docker run -t headless --build -d >"$artifacts/run-build.log" 2>&1
# ycpss91255-lab/base#1549: --build is a silent no-op without a root build.sh,
# so skip the test-stage report and check the detached service directly.
headless=$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=headless)
[[ -n "$headless" ]]
just docker stop

status=0
just docker run -t headless -- bash -c 'exit 7' || status=$?
[[ "$status" -eq 7 ]]

wait_for_headless() {
  local deadline=$((SECONDS + 90))
  while :; do
    headless=$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=headless)
    [[ -z "$headless" ]] || return 0
    if ! kill -0 "$foreground_pid" 2>/dev/null || (( SECONDS >= deadline )); then
      echo 'Foreground run did not bring up the headless service.' >&2
      return 1
    fi
    sleep 0.2
  done
}

wait_for_interrupt() {
  local status=0
  timeout 60s tail --pid="$foreground_pid" -f /dev/null
  wait "$foreground_pid" || status=$?
  foreground_pid=''
  [[ "$status" -eq 0 || "$status" -eq 130 ]]
}

# Job control gives each invocation its own process group, as with a terminal Ctrl+C.
set -m
just docker run -t headless &
foreground_pid=$!
wait_for_headless
network=$(docker network ls -q --filter "label=com.docker.compose.project=$project")
[[ -n "$network" ]]
kill -INT -- "-$foreground_pid"
wait_for_interrupt
remaining=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
[[ -z "$remaining" ]]
network=$(docker network ls -q --filter "label=com.docker.compose.project=$project")
[[ -z "$network" ]]

just docker run -t headless --no-rm &
foreground_pid=$!
wait_for_headless
kill -INT -- "-$foreground_pid"
wait_for_interrupt
set +m
remaining=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
[[ -n "$remaining" && "$remaining" == "$headless" ]]

headless_ref=$(docker inspect --format '{{.Config.Image}}' "$headless")
if [[ "${ISAAC_CI_DAEMON_PRUNE:-}" == 1 ]]; then
  decoy="cc-${project}-${scratch##*.}"
  orphan_network="cc-${project}-${scratch##*.}-orphan"
  fixture_label="ci.headless-just.fixture=$decoy"
  # stop --prune is daemon-wide. Its unused-network cutoff is 10 minutes.
  docker network create --label "com.docker.compose.project=$project-orphan" \
    --label "$fixture_label" "$orphan_network"
  network_prunable_at=$((SECONDS + 601))

  image=$(docker inspect --format '{{.Image}}' "$headless")
  docker create --cidfile "$scratch/decoy.cid" --name "$decoy" --label "com.docker.compose.project=$project-decoy" "$image"

  # The daemon-wide image prune selects dangling images older than 24 hours.
  # COPY gives the scratch image a real layer. Load it untagged with an old
  # creation timestamp so the fixture is eligible without a day-long wait.
  mkdir "$scratch/prune-image"
  touch "$scratch/prune-image/marker"
  printf 'FROM scratch\nCOPY marker /marker\n' >"$scratch/prune-image/Dockerfile"
  network_wait=$((network_prunable_at - SECONDS))
  if (( network_wait > 0 )); then
    sleep "$network_wait"
  fi
  fixture_image=$(docker build -q --load --provenance=false --build-arg SOURCE_DATE_EPOCH=946684800 \
    --label "$fixture_label" "$scratch/prune-image")
  dangling_image=$(docker image ls -q --no-trunc --filter dangling=true --filter "label=$fixture_label")
  [[ "$dangling_image" == "$fixture_image" ]]
  docker network inspect "$orphan_network" >/dev/null
  just docker stop --prune
  networks_after=$(docker network ls -q --filter "label=$fixture_label")
  [[ -z "$networks_after" ]]
  images_after=$(docker image ls -aq --no-trunc --filter "label=$fixture_label")
  [[ -z "$images_after" ]]
  docker container inspect "$decoy" >/dev/null
  remaining=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
  [[ -z "$remaining" ]]
  docker rm "$decoy"
  rm -- "$scratch/decoy.cid"
else
  just docker stop
fi

just docker setup remove --local network.network_name
just docker setup remove --local network.mode
just docker setup apply
containers_before=$(docker ps -aq --filter "label=com.docker.compose.project=$project" | sort)
image_before=$(docker image inspect --format '{{.Id}}' "$headless_ref")
just docker start -h >"$artifacts/start-help.log" 2>&1
containers_after=$(docker ps -aq --filter "label=com.docker.compose.project=$project" | sort)
image_after=$(docker image inspect --format '{{.Id}}' "$headless_ref")
[[ "$containers_before" == "$containers_after" ]]
[[ "$image_before" == "$image_after" ]]
grep -F 'Usage: just docker start' "$artifacts/start-help.log"
if grep -E '^\[(build|run)\]' "$artifacts/start-help.log"; then
  echo 'The help command invoked a lifecycle wrapper.' >&2
  exit 1
fi

wait_for_devel() {
  local running
  while :; do
    running=$(docker ps -q --filter "label=com.docker.compose.project=$project" --filter label=com.docker.compose.service=devel)
    [[ -n "$running" ]] && return 0
    if ! kill -0 "$foreground_pid" 2>/dev/null; then
      echo 'Foreground command exited before the devel container was observed.' >&2
      return 1
    fi
    sleep 1
  done
}

# Keep the attached devel shell open until docker ps observes it. On EOF
# run.sh brings the project down, so inspecting it after start exits is too late.
export BUILDKIT_PROGRESS=plain COMPOSE_PROGRESS=plain
mkfifo "$scratch/start-input"
exec 3<>"$scratch/start-input"
set -m
just docker start <"$scratch/start-input" 3>&- >"$artifacts/start.log" 2>&1 &
foreground_pid=$!
wait_for_devel
printf 'exit\n' >&3
exec 3>&-
wait "$foreground_pid"
foreground_pid=''
set +m
awk -v tag="${headless_ref%:*}:devel" '
  /naming to / && index($0 " ", tag " ") { built = 1 }
  built && /^\[run\]   setup\.toml / { ran = 1 }
  END { exit !ran }
' "$artifacts/start.log"

just docker start --no-cache -vv </dev/null >"$artifacts/start-no-cache.log" 2>&1
grep -E '^\++ docker compose .* build (.* )?--no-cache (.* )?devel$' "$artifacts/start-no-cache.log"

mkfifo "$scratch/run-input"
exec 4<>"$scratch/run-input"
set -m
just docker run <"$scratch/run-input" 4>&- >"$artifacts/run-foreground.log" 2>&1 &
foreground_pid=$!
wait_for_devel
printf 'exit\n' >&4
exec 4>&-
wait "$foreground_pid"
foreground_pid=''
set +m
remaining=$(docker ps -aq --filter "label=com.docker.compose.project=$project")
[[ -z "$remaining" ]]

just docker run -t headless -d
just docker exec -T -t headless bash -lc true
printf 'echo isaac-exec-i-ok\n' | just docker exec -i -t headless bash >"$artifacts/exec-i.log"
tr -d '\r' <"$artifacts/exec-i.log" | grep -Fx 'isaac-exec-i-ok'

status=0
just docker exec -T -t headless -- bash -c 'exit 7' || status=$?
[[ "$status" -eq 7 ]]
script -qec '
  just docker exec -T -t headless test ! -t 1 &&
  just docker exec -i -t headless bash -c "test -t 0 && test -t 1"
' /dev/null </dev/null
if just docker exec -T -t headless -- --version >"$artifacts/exec-separator.log" 2>&1; then
  echo 'Expected the container to reject the missing executable --version.' >&2
  exit 1
fi
grep -F 'exec: "--version": executable file not found' "$artifacts/exec-separator.log"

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

readme_remote_scene=$(grep -Ex 'just run scene https://[^ ]+/nova_carter\.usd --ground --outputs [a-z0-9_,]+' README.md)
read -r -a readme_remote_command <<<"$readme_remote_scene"
python3 "$root/script/ci/headless_readme_acceptance.py" "$artifacts/nova-carter.log" "${readme_remote_command[3]}" -- "${readme_remote_command[@]}"
grep -F "usd=${readme_remote_command[3]} " "$artifacts/nova-carter.log" | grep -F 'playing=True'

unreachable_url="${remote_url%.usda}-missing.usda"
if just run scene "$unreachable_url" >"$artifacts/unreachable.log" 2>&1; then
  echo 'Expected the scene command to fail for the missing remote USD.' >&2
  exit 1
fi
grep -rF "open_stage failed for $unreachable_url" "$artifacts/unreachable.log" "$bundle/isaac-sim/kit/logs"

timeout -k 30s 5m just run scene "$usd" --driver test/fixtures/headless_just_driver.py 2>&1 | tee "$artifacts/driver.log"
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
