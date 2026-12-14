#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
fixture=$(mktemp -d)
trap 'rm -rf "${fixture}"' EXIT
cd "${root}"
cp --parents test/assert_pytest_baseline.sh script/ci/check_forbidden_names.py \
  script/ci/check_stale_naming.py script/ci/git_common_mount.sh \
  .base/dist/script/base/just-version.sh .base/dockerfile/Dockerfile.test-tools "${fixture}"
cd "${fixture}"
git init -q
printf 'synthetic scan token\n' > tracked.txt
git add -- tracked.txt
mkdir -p framework test/unit/pytest
printf 'HOSTED_UNIT_BASELINE = 1\nHOSTED_UNIT_BASELINE_CORE = 1\n' > test/pytest-baseline.txt
printf '[pytest]\npythonpath = framework\nmarkers = core\n' > pytest.ini
cat > framework/isaac_devkit.py <<'PY'
import subprocess
import sys
from pathlib import Path


def scan():
    script = Path(__file__).resolve().parents[1] / "script/ci/check_forbidden_names.py"
    return subprocess.run([sys.executable, script, "--allow-unset"], check=False)
PY
cat > test/unit/pytest/test_probe.py <<'PY'
import os
from pathlib import Path

import pytest

from isaac_devkit import scan

pytestmark = pytest.mark.core
names_file = Path(__file__).resolve().parents[3] / "expected_names"
expected_names = names_file.read_text() if names_file.exists() else None
if os.environ.get("FORBIDDEN_NAMES") != expected_names:
    raise ValueError("FORBIDDEN_NAMES changed during hosted collection")


def test_scan():
    assert scan().returncode == (1 if expected_names else 0)
PY

run_core() {
  # The probe checkout has no tests for script/ci, so its coverage total is meaningless.
  # The full hosted run enforces coverage.
  env HOSTED_COVERAGE=off "$@" ./test/assert_pytest_baseline.sh --group core 2>&1 | tee run.log
}

names='absent token,synthetic scan token'
printf '%s' "${names}" > expected_names
run_core env FORBIDDEN_NAMES="${names}"
grep -Fq 'tracked.txt:1 (pattern 2)' run.log
grep -Eq '^PASSED .*test_probe.py::test_scan$' run.log

rm expected_names
run_core env -u FORBIDDEN_NAMES
grep -Fq 'SKIPPED: FORBIDDEN_NAMES secret not provided' run.log
grep -Eq '^PASSED .*test_probe.py::test_scan$' run.log

printf '\n\ndef test_skip():\n    pytest.skip("hosted skip probe")\n' >> test/unit/pytest/test_probe.py
if run_core env -u FORBIDDEN_NAMES; then
  exit 1
fi
grep -Fxq 'core group has skipped tests (a skipped test is not a pass)' run.log
