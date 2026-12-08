import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.core

REPO_ROOT = Path(__file__).resolve().parents[3]
FRAMEWORK_DIR = REPO_ROOT / "framework"
RUNNER = Path(__file__).parent / "_capture_noise_runner.py"
PYTHON_SH = "/isaac-sim/python.sh"
CAPTURE_TIMEOUT_SEC = 600

_MARKER_RE = re.compile(
    r"\[CAPTURE NOISE\] leg=(\S+) mode=(\S+) noise=([0-9.]+) "
    r"std=([0-9.]+) black=([0-9.]+)"
)

DEFAULT_CEILING = 10.0
CONVERGED_CEILING = 10.0


@pytest.fixture(scope="module")
def legs():
    """Run the two-leg capture once; return {leg name: parsed marker}."""
    env = dict(os.environ)
    env["PYTHONPATH"] = (
        str(FRAMEWORK_DIR) + os.pathsep + env.get("PYTHONPATH", "")
    )
    result = subprocess.run(
        [PYTHON_SH, str(RUNNER)],
        capture_output=True,
        text=True,
        timeout=CAPTURE_TIMEOUT_SEC,
        env=env,
    )
    if result.returncode != 0 or "[CAPTURE NOISE]" not in result.stdout:
        sys.stderr.write(
            f"\n--- capture runner stdout ---\n{result.stdout}\n"
            f"--- stderr ---\n{result.stderr}\n"
        )
    parsed = {
        m.group(1): {
            "mode": m.group(2),
            "noise": float(m.group(3)),
            "std": float(m.group(4)),
            "black": float(m.group(5)),
        }
        for m in _MARKER_RE.finditer(result.stdout)
    }
    assert set(parsed) == {"default", "converged"}, (
        f"expected both capture legs, got {sorted(parsed)}"
    )
    return parsed


def test_default_render_product_is_denoised_by_ngx(legs):
    default = legs["default"]
    assert default["mode"] == "RealTimePathTracing"
    assert default["noise"] < DEFAULT_CEILING, (
        f"the unconfigured render product is speckled "
        f"(noise={default['noise']:.3f}); NGX is probably not available in "
        f"the container (check gpu_capabilities, isaac#279 / #285)"
    )


def test_recipe_lands_on_the_render_product_prim(legs):
    assert legs["converged"]["mode"] == "PathTracing"


def test_converged_capture_is_clean(legs):
    converged = legs["converged"]
    assert converged["noise"] < CONVERGED_CEILING, (
        f"converged capture is still speckled (noise={converged['noise']:.3f})"
    )
    assert converged["black"] == 0.0, (
        f"converged capture still has fully black pixels "
        f"({converged['black']:.5f}); single-sample misses read as black"
    )
