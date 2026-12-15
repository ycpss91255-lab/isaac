#!/usr/bin/env bash
set -euo pipefail

if python3 -c 'import tomllib' 2>/dev/null; then
  exec python3 "$@"
fi

exec docker run --rm -i --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD:$PWD:ro" -w "$PWD" "${CI_PYTHON_IMAGE:-python:3.12-slim}" python3 "$@"
