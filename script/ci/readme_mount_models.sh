#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 || $1 != /* || $1 == *[[:space:][:cntrl:]]* ]]; then
  echo "Usage: readme_mount_models.sh <absolute-model-dir-without-spaces>" >&2
  exit 2
fi

output=$(mktemp setup.local.toml.XXXXXXXX)
trap 'rm -f -- "$output"' EXIT
python3 - "$1" > "$output" <<'PY'
import json
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

local = Path("setup.local.toml")
sample = Path("setup.isaac_sample.toml").read_text(encoding="utf-8")
existing = ""
if local.exists():
    existing = local.read_text(encoding="utf-8")
    config = tomllib.loads(existing)
    if "volumes" in config or "environment" in config:
        sys.exit("setup.local.toml already defines [[volumes]] or [environment]. Merge the sample manually.")
    existing += "\n"

lines = sample.split("\n")
source = 'source = "/path/to/models"'
if lines.count(source) != 1 or source in existing.splitlines():
    sys.exit(f"Expected exactly one model source line, supplied by setup.isaac_sample.toml: {source}")
lines[lines.index(source)] = "source = " + json.dumps(sys.argv[1], ensure_ascii=False)
sys.stdout.write(existing + "\n".join(lines))
PY
if [[ -f setup.local.toml ]]; then
  chmod --reference=setup.local.toml "$output"
fi
mv -- "$output" setup.local.toml
