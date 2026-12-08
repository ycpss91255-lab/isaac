#!/usr/bin/env bash
set -euo pipefail

cd /isaac-sim
rc=0
python3 run_tests.py --suite startuptests --output /tmp/r.xml || rc=$?

mkdir -p /artifacts/kit-logs || true
cp -r "${HOME}/.nvidia-omniverse/logs/." /artifacts/kit-logs/ || true
exit "${rc}"
