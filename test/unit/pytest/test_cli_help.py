import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(("command", "description"), [
    (("-m", "isaac_devkit.run_scene"), "Launch a USD scene"),
    (("script/ci/check_forbidden_names.py",), "names configured in the"),
    (("script/ci/check_no_ai_attribution.py",), "commit in a PR range"),
    (("script/ci/check_no_recursive_chown.py",), "recursive Dockerfile ownership"),
    (("script/ci/check_stale_naming.py",), "retired Docker commands"),
    (("script/ci/track_isaac_sim.py",), "packaged test inventory"),
    (("script/ci/upstream_watch.py",), "Watch upstream issues"),
    (("script/docker/install_plugins.py",), "Install tagged Git plugin sources"),
    (("test/integration/pytest/_output_parity_runner.py",), "compare saved ticks"),
])
def test_help_describes_command_without_docstrings(command, description):
    result = subprocess.run(
        [sys.executable, "-OO", *command, "--help"],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "framework")},
        capture_output=True,
        text=True,
        check=True,
    )
    assert description in " ".join(result.stdout.split())
