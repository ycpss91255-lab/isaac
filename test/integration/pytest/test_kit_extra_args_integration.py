import json
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER_SCRIPT = Path(__file__).parent / "_kit_extra_args_runner.py"
SCRIPT_DIR = REPO_ROOT / "framework"
PYTHON_SH = "/isaac-sim/python.sh"
SUBPROC_TIMEOUT_SEC = 180


def _run(tmp_path, extra_args):
    usd = tmp_path / "stub.usda"
    usd.write_text(
        '#usda 1.0\n(\n    upAxis = "Z"\n    metersPerUnit = 1.0\n)\n\n'
        'def Xform "World"\n{\n}\n',
        encoding="utf-8",
    )
    config = tmp_path / "kit.toml"
    config.write_text(f"[kit]\nextra_args = {json.dumps(extra_args)}\n")
    env = {**os.environ, "ISAAC_CONFIG": str(config)}
    result = subprocess.run(
        [PYTHON_SH, str(RUNNER_SCRIPT),
         "--script-dir", str(SCRIPT_DIR), "--usd-path", str(usd)],
        capture_output=True, text=True, timeout=SUBPROC_TIMEOUT_SEC, env=env,
    )
    assert result.returncode == 0, result.stdout[-1000:] + result.stderr[-1000:]
    return result.stdout


def test_extra_arg_is_visible_in_carb_settings(tmp_path):
    out = _run(tmp_path, ["--/app/isaac_test/marker=1"])
    assert "[MARKER] 1" in out, out[-1000:]


def test_marker_absent_with_empty_extra_args(tmp_path):
    out = _run(tmp_path, [])
    assert "[MARKER] None" in out, out[-1000:]
