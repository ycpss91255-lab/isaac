#!/usr/bin/env bash
# Exercise the vendored commands against Isaac's justfiles and configuration.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
scratch=$(mktemp -d)
fixture_label=''
cleanup() {
  local status=$?
  if [[ -n "$fixture_label" ]]; then
    docker ps -aq --filter "label=$fixture_label" | xargs -r docker rm -f || status=1
    docker network ls -q --filter "label=$fixture_label" | xargs -r docker network rm || status=1
  fi
  rm -rf -- "$scratch"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

git clone --no-hardlinks "$root" "$scratch/clone"
cd "$scratch/clone"
git config --local user.name "Isaac CI"
git config --local user.email "ci@example.org"
export SETUP_LANG=en

expect_failure() {
  local expected=$1 message=$2 status=0
  shift 2
  "$@" </dev/null >"$scratch/failure.log" 2>&1 || status=$?
  cat "$scratch/failure.log"
  if [[ "$status" != "$expected" ]]; then
    printf 'Expected %s to exit %s, got %s\n' "$*" "$expected" "$status" >&2
    return 1
  fi
  grep -F -- "$message" "$scratch/failure.log"
}

check_listing() {
  local file=$1 prefix=$2 recipe
  shift 2
  for recipe in "$@"; do
    grep -E "^[[:space:]]*${prefix}${recipe}:?([[:space:]]|$)" "$file"
  done
}

docker_recipes=(build run start exec stop prune setup setup-tui)
base_recipes=(upgrade update init completions)
just >"$scratch/just-list"
check_listing "$scratch/just-list" '' docker base template run setup test
just docker >"$scratch/docker-list"
check_listing "$scratch/docker-list" '' "${docker_recipes[@]}"
just base >"$scratch/base-list"
check_listing "$scratch/base-list" '' "${base_recipes[@]}"
just template >"$scratch/template-list"
check_listing "$scratch/template-list" 'just template ' new

just docker help >"$scratch/docker-help"
just base help >"$scratch/base-help"
just template help >"$scratch/template-help"
for module in docker base template; do
  grep -Fx "Available recipes ($module):" "$scratch/$module-help"
done
check_listing "$scratch/docker-help" 'just docker ' "${docker_recipes[@]}"
check_listing "$scratch/base-help" 'just base ' "${base_recipes[@]}"
check_listing "$scratch/template-help" 'just template ' new

just base init
git diff --cached | tee "$scratch/init.diff"
git status --porcelain >"$scratch/init-status"
just base init
git status --porcelain | diff -u "$scratch/init-status" -
git diff --cached | diff -u "$scratch/init.diff" -

just base update 2>&1 | tee "$scratch/update.log"
grep -F 'Local:' "$scratch/update.log"
grep -F 'Latest:' "$scratch/update.log"
cp .base/.version "$scratch/version"
git status --porcelain >"$scratch/upgrade-status"
just base upgrade "$(cat .base/.version)" 2>&1 | tee "$scratch/upgrade.log"
grep -F "Already at $(cat "$scratch/version")" "$scratch/upgrade.log"
cmp "$scratch/version" .base/.version
git status --porcelain | diff -u "$scratch/upgrade-status" -

mkdir "$scratch/home"
(
  unset XDG_DATA_HOME XDG_CONFIG_HOME
  HOME="$scratch/home" just base completions install --shell bash
)
[[ -s "$scratch/home/.local/share/bash-completion/completions/just" ]]

just template new foo
[[ -d script/local/foo ]]
grep -Fx "mod? foo 'foo/justfile.foo'" script/local/justfile.local
just foo | grep -Fx 'hello from the foo group'
expect_failure 1 'already exists' just template new foo
expect_failure 2 'invalid group name' just template new Bad_Name

just docker setup >"$scratch/setup-usage" 2>&1
grep -F 'Usage: ./setup.sh' "$scratch/setup-usage"
expect_failure 1 'Usage: setup.sh show' just docker setup show
just docker setup show image.rule_1 | grep -Fx 'string:isaac'
just docker setup list >"$scratch/setup-list"
grep -Fx '[environment]' "$scratch/setup-list"
grep -Fx 'env_1 = ACCEPT_EULA=Y' "$scratch/setup-list"

cp setup.toml "$scratch/before-tui"
python3 "$root/script/ci/tui_drive.py" just docker setup-tui
cmp "$scratch/before-tui" setup.toml

# Confirmed deploy builds and exports the registry-backed Isaac image. Its
# default target is runtime, a stage the Isaac Dockerfile does not provide.
expect_failure 1 'pass -y' just docker setup deploy

just docker setup apply
just docker setup check-drift
just docker setup set image.rule_1 string:x
grep -Fx 'rule = "string:x"' setup.toml
expect_failure 1 'setup.toml modified since last setup' just docker setup check-drift
just docker setup apply
just docker setup check-drift

check_mount() {
  grep -Pzq "\\[\\[volumes\\]\\]\nsource = \"$2\"\ntarget = \"$3\"\nmode = \"ro\"\n" "$1"
}

just docker setup add volumes.mount /a:/b:ro
check_mount setup.toml /a /b
just docker setup set environment.env_10 CI_SCOPE=repo
grep -Fx 'env_10 = "CI_SCOPE=repo"' setup.toml
just docker setup remove environment.env_10
if grep -E '^[[:space:]]*env_10[[:space:]]*=' setup.toml; then exit 1; fi
[[ ! -e setup.local.toml ]]

cp setup.toml "$scratch/repo-override"
just docker setup set --local environment.env_10 CI_SCOPE=local
grep -Fx 'env_10 = "CI_SCOPE=local"' setup.local.toml
just docker setup add --local volumes.mount /local-a:/local-b:ro
check_mount setup.local.toml /local-a /local-b
just docker setup remove --local environment.env_10
if grep -E '^[[:space:]]*env_10[[:space:]]*=' setup.local.toml; then exit 1; fi
check_mount setup.local.toml /local-a /local-b
cmp "$scratch/repo-override" setup.toml

expect_failure 1 'pass --yes' just docker setup reset
cmp "$scratch/repo-override" setup.toml
just docker setup reset --yes
cmp "$scratch/repo-override" setup.toml.bak
[[ ! -e setup.toml ]]
just docker setup show image.rule_1 | grep -Fx 'prefix:docker_'

expect_failure 2 'No prune target selected' just docker prune
just docker prune --networks --dry-run | grep -Fx '[dry-run] docker network prune -f --filter until=10m'

# Network prune acts on the whole daemon. Only ephemeral GitHub-hosted VMs
# may run it. The label restricts fixture cleanup, not the prune itself.
if [[ "${GITHUB_ACTIONS:-}" != true || "${RUNNER_ENVIRONMENT:-}" != github-hosted ]]; then
  echo 'SKIP real prune: not an ephemeral hosted runner'
  exit 0
fi
fixture="cc-base-commands-${scratch##*.}"
fixture_label="ci.base-commands.fixture=$fixture"
docker network create --label "$fixture_label" "$fixture-unused"
docker network create --label "$fixture_label" "$fixture-active"
docker run -d --name "$fixture" --label "$fixture_label" --network "$fixture-active" alpine:3 sleep 600
sleep 2
just docker prune --networks --until 1s
remaining=$(docker network ls --filter "label=$fixture_label" --format '{{.Name}}')
[[ "$remaining" == "$fixture-active" ]]
[[ $(docker inspect --format '{{.State.Running}}' "$fixture") == true ]]
