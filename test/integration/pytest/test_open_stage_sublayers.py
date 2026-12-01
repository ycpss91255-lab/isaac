"""Check IsaacDriver stage completion and unsupported input in one Kit boot."""

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

PYTHON_SH = Path("/isaac-sim/python.sh")
RUNNER = Path(__file__).with_name("_open_stage_sublayers_runner.py")


def test_open_stage_sublayers_and_unsupported_extension():
    if not PYTHON_SH.is_file():
        pytest.skip("requires Isaac Sim")
    result = subprocess.run(
        [str(PYTHON_SH), str(RUNNER)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, timeout=240,
    )
    print(result.stdout)
    # Kit shutdown can exit zero even when a runner assertion raised.
    lines = result.stdout.splitlines()
    assert result.returncode == 0 and "[OPEN STAGE CHECKS PASSED]" in lines
    if os.environ.get("ISAAC_OPEN_STAGE_DELAYED_PAYLOAD") != "0":
        assert "[HTTP PAYLOAD COMPOSED AT DRIVER RETURN]" in lines
