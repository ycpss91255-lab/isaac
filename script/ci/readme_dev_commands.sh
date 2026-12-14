#!/usr/bin/env bash
# Exercise the README development commands on a CPU runner.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

readme_commands=$(awk '
  /^## Development and tests$/ { section = 1; next }
  section && /^## / { exit }
  section && /^just / { print; next }
  section {
    count = split($0, spans, "`")
    for (i = 2; i < count; i += 2) {
      if (spans[i] ~ /^just /) print spans[i]
    }
  }
' README.md)

commands=()
for expected in \
  'just setup slug' \
  'just docker setup apply' \
  'just docker build' \
  'just docker run -d' \
  'just docker exec bash -lc true' \
  'just docker stop' \
  'just test' \
  'just test hosted'; do
  if ! command=$(grep -Fx -m1 -- "$expected" <<< "$readme_commands"); then
    printf 'README Development and tests is missing: %s\n' "$expected" >&2
    exit 1
  fi
  commands+=("$command")
done
if ! badge_command=$(grep -Ex -m1 'just test coverage-badge [^[:space:]]+' \
  <<< "$readme_commands"); then
  printf 'README Development and tests is missing: just test coverage-badge <version>\n' >&2
  exit 1
fi

baseline=$(sed -nE 's/^HOSTED_UNIT_BASELINE[[:space:]]*=[[:space:]]*([0-9]+)[[:space:]]*$/\1/p' \
  test/pytest-baseline.txt)
if [[ ! "$baseline" =~ ^[0-9]+$ ]]; then
  printf 'Expected one numeric HOSTED_UNIT_BASELINE in test/pytest-baseline.txt\n' >&2
  exit 1
fi

scratch=$(mktemp -d)
badge_checkout="$scratch/checkout"
cleanup() {
  if [[ -f "$badge_checkout/.git" ]]; then
    git worktree remove --force "$badge_checkout"
  fi
  rm -rf -- "$scratch"
}
trap cleanup EXIT

listing=$(just --list --list-submodules | awk '{print $1}')
for name in scene stream slug hosted coverage-badge docker: base: template:; do
  if ! grep -Fxq "$name" <<< "$listing"; then
    printf 'Missing from just recipe listing: %s\n' "$name" >&2
    exit 1
  fi
done

for command in "${commands[@]}"; do
  read -r -a args <<< "$command"
  case "$command" in
    'just docker exec bash -lc true')
      # Compose expects a terminal for this invocation.
      script -q -e -c "$command" /dev/null < /dev/null
      ;;
    'just test')
      "${args[@]}" | tee "$scratch/hosted-default.log"
      ;;
    'just test hosted')
      "${args[@]}" | tee "$scratch/hosted.log"
      ;;
    *) "${args[@]}" ;;
  esac
done

for log in "$scratch/hosted-default.log" "$scratch/hosted.log"; do
  collected=$(sed -n 's/^hosted-unit collected = //p' "$log")
  if [[ "$collected" != "$baseline" ]]; then
    printf '%s: Expected hosted-unit collected = %s, got %s\n' "$log" "$baseline" "${collected:-no count}" >&2
    exit 1
  fi
done

# The hosted suite includes tests that inspect Git-tracked paths.
git worktree add --quiet --detach "$badge_checkout" HEAD
(
  cd "$badge_checkout"
  badge=doc/badge/coverage.svg
  cp -- "$badge" "$scratch/previous.svg"
  read -r -a args <<< "${badge_command% *}"
  "${args[@]}" v0.0.0-ci
  if [[ ! -s "$badge" ]] || cmp -s -- "$badge" "$scratch/previous.svg"; then
    printf 'just test coverage-badge did not produce a new %s\n' "$badge" >&2
    exit 1
  fi
)
