#!/usr/bin/env bash
# Check a formal X/Y tag in a checkout containing all tags of the repository.
# gh reads the latest main.yaml push result for the exact RC tag and commit.
set -euo pipefail

if [[ $# != 1 || ! $1 =~ ^v[0-9]+\.[0-9]+\.0$ ]]; then
  echo "usage: check_release_tree.sh vX.Y.0" >&2
  exit 2
fi
final=$1
final_tree=$(git rev-parse --verify "refs/tags/${final}^{tree}")
rc=
while IFS= read -r tag; do
  if [[ ${tag#"${final}-rc"} =~ ^[0-9]+$ ]]; then
    rc=$tag
    break
  fi
done < <(git tag --list --sort=-version:refname "${final}-rc[0-9]*")
if [[ -z $rc ]]; then
  echo "No RC tag found for ${final}" >&2
  exit 1
fi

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
