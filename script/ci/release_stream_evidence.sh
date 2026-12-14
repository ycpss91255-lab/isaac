#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 || ( $1 != full && $1 != formal ) ]]; then
  echo "usage: release_stream_evidence.sh full|formal VERSION" >&2
  exit 2
fi
ci_dir=$(dirname "${BASH_SOURCE[0]}")
if [[ $1 == full ]]; then
  sha=${GITHUB_SHA:?}
  run_id=${GITHUB_RUN_ID:?}
  # The GPU job may have run in an earlier attempt than this release job
  # (release-only re-run), so the attempt is whatever the artifact attests.
  attempt=
else
  rc=$(bash "${ci_dir}/latest_release_rc.sh" "$2")
  sha=$(git rev-parse --verify "refs/tags/${rc}^{commit}")
  run_id=$(gh run list --all --workflow main.yaml --event push --branch "$rc" \
    --commit "$sha" --limit 1 --json databaseId,conclusion \
    --jq '.[0] | select(.conclusion == "success") | .databaseId')
  if [[ ! $run_id =~ ^[1-9][0-9]*$ ]]; then
    echo "No successful latest main.yaml push for ${rc} at ${sha}" >&2
    exit 1
  fi
  attempt=$(gh api "repos/${GITHUB_REPOSITORY:?}/actions/runs/${run_id}" --jq .run_attempt)
  if [[ ! $attempt =~ ^[1-9][0-9]*$ ]]; then
    echo "Missing run attempt for ${rc} run ${run_id}" >&2
    exit 1
  fi
fi

out=$(mktemp -d)
gh run download "$run_id" -n stream-visual-e2e -D "$out"
attempt_args=()
[[ -z $attempt ]] || attempt_args=(--run-attempt "$attempt")
python3 "${ci_dir}/verify_stream_evidence.py" "$out" --sha "$sha" --run-id "$run_id" "${attempt_args[@]}"
