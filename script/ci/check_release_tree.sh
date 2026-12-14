#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 || ! $1 =~ ^v[0-9]+\.[0-9]+\.0$ ]]; then
  echo "usage: check_release_tree.sh vX.Y.0" >&2
  exit 2
fi
final=$1
final_tree=$(git rev-parse --verify "refs/tags/${final}^{tree}")
rc=$(bash "$(dirname "${BASH_SOURCE[0]}")/latest_release_rc.sh" "$final")

rc_commit=$(git rev-parse --verify "refs/tags/${rc}^{commit}")
rc_tree=$(git rev-parse --verify "${rc_commit}^{tree}")
if [[ $final_tree != "$rc_tree" ]]; then
  echo "${final} tree ${final_tree} differs from ${rc} tree ${rc_tree}" >&2
  exit 1
fi

conclusion=$(gh run list --all --workflow main.yaml --event push --branch "$rc" \
  --commit "$rc_commit" --limit 1 --json conclusion --jq '.[0].conclusion')
if [[ $conclusion != success ]]; then
  echo "No successful latest main.yaml push for ${rc} at ${rc_commit} (${conclusion:-missing})" >&2
  exit 1
fi
echo "${final} matches validated ${rc} (tree ${final_tree})"
