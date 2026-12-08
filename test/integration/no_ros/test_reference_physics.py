"""Run the same official Cartpole stage through the USD launcher in each engine."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "test"))
from reference_physics import CARTPOLE, assert_physics_run

pytestmark = pytest.mark.core


@pytest.mark.parametrize("engine", ["physx", "newton"])
def test_reference_usd_runs_physics(engine):
    driver = Path(__file__).with_name("_reference_physics_driver.py")
    python_path = [str(ROOT / "framework")]
    if os.environ.get("PYTHONPATH"):
        python_path.append(os.environ["PYTHONPATH"])
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(python_path),
        "ISAAC_LIVESTREAM": "0",
        "ISAAC_IO_PLUGIN": "",
        "ISAAC_PHYSICS_ENGINE": engine,
        "ISAAC_KIT_EXTRA_ARGS": (
            "--enable isaacsim.physics.newton.tensors" if engine == "newton" else ""
        ),
    }
    proc = subprocess.run(
        ["/isaac-sim/python.sh", "-m", "isaac_devkit.run_scene",
         str(CARTPOLE), "--driver", str(driver)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        check=False, timeout=900,
    )
    assert proc.returncode == 0, proc.stdout[-6000:]
    prefix = "[REFERENCE_PHYSICS] "
    reports = [
        line.removeprefix(prefix) for line in proc.stdout.splitlines()
        if line.startswith(prefix)
    ]
    assert len(reports) == 1, proc.stdout[-6000:]
    assert_physics_run(json.loads(reports[0]), engine)
    print(prefix + reports[0])
