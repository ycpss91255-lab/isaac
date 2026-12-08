#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
fixture=$(mktemp -d)
trap 'rm -rf "${fixture}"' EXIT
cd "${root}"
cp --parents test/assert_pytest_baseline.sh script/ci/{check_forbidden_names.py,check_stale_naming.py,git_common_mount.sh} \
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
from pathlib import Path

import pytest

from isaac_devkit import scan

pytestmark = pytest.mark.core


def test_scan():
    expected = Path(__file__).resolve().parents[3] / "expected_rc"
    assert scan().returncode == int(expected.read_text())
PY

echo 1 > expected_rc
FORBIDDEN_NAMES='absent token,synthetic scan token' ./test/assert_pytest_baseline.sh --group core > run.log 2>&1 || {
  cat run.log
  exit 1
}
cat run.log
grep -Fq 'tracked.txt:1 (pattern 2)' run.log
grep -Eq '^PASSED .*test_probe.py::test_scan$' run.log

echo 0 > expected_rc
printf '\n\ndef test_skip():\n    pytest.skip("hosted skip probe")\n' >> test/unit/pytest/test_probe.py
if env -u FORBIDDEN_NAMES ./test/assert_pytest_baseline.sh --group core > run.log 2>&1; then
  cat run.log
  exit 1
fi
cat run.log
grep -Fq 'SKIPPED: FORBIDDEN_NAMES secret not provided' run.log
grep -Eq '^PASSED .*test_probe.py::test_scan$' run.log
grep -Fxq 'core group has skipped tests (a skipped test is not a pass)' run.log
