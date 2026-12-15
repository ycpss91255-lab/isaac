#!/usr/bin/env bash
set -euo pipefail

launcher=(python3 -m isaac_devkit.launch_kit)
if [[ "${RUNHEADLESS_DRYRUN:-0}" == 1 ]]; then
  "${launcher[@]}" --dry-run /isaac-sim/runheadless.sh -- "$@"
  exit
fi
exec "${launcher[@]}" /isaac-sim/runheadless.sh -- "$@"
