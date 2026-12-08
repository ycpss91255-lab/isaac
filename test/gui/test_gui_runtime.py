"""Trigger the Cube menu in a fresh Isaac Sim desktop on the container's Xvfb."""

import json
import os
from pathlib import Path
import subprocess

import pytest

pytestmark = pytest.mark.gui


def test_create_cube(tmp_path):
    extensions = subprocess.check_output(["xdpyinfo", "-queryExtensions"], text=True)
    assert "GLX" in extensions.split(), "Xvfb must advertise GLX"
    probe = Path(__file__).with_name("gui_probe.py")
    ready = tmp_path / "ready.json"
    result = tmp_path / "stage.json"
    menu = os.environ.get("GUI_TEST_MENU", "Create/Shape/Cube")
    run = subprocess.run([
        "timeout", "-k", "10", "900", "/isaac-sim/python.sh", str(probe),
        str(ready), str(result), menu,
    ], check=False)
    if run.returncode in (124, 137) and not ready.exists():
        pytest.fail("就緒逾時 (Kit startup or UI polling)")
    assert run.returncode == 0, f"Kit probe exited {run.returncode}"
    assert result.is_file(), f"Kit exited before completing {menu}"
    stage = json.loads(result.read_text())
    if "error" in stage:
        pytest.fail(stage["error"])
    assert ready.is_file(), "Kit exited before reporting GUI readiness"
    new_cubes = sorted(set(stage["cube_paths_after"]) - set(stage["prim_paths_before"]))
    assert new_cubes, f"{menu} did not create a new Cube prim"
    print(f"Ready in {ready.read_text()} s; {menu} created {new_cubes}")
