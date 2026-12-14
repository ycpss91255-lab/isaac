"""Hosted acceptance wiring and setup TUI terminal behavior."""

import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from gpu_pin import GPU_JOBS

pytestmark = pytest.mark.docs

ROOT = Path(__file__).resolve().parents[3]
JOB = "docs-base-commands"


def test_gate_requires_the_hosted_base_commands_script():
    jobs = yaml.safe_load((ROOT / ".github/workflows/main.yaml").read_text())["jobs"]
    job = jobs[JOB]
    assert JOB in jobs["gate"]["needs"] and JOB not in GPU_JOBS
    assert job["runs-on"] == "ubuntu-latest"
    assert not job.get("continue-on-error")
    step, = [step for step in job["steps"] if step.get("run") == "bash script/ci/base_commands.sh"]
    assert "if" not in step and not step.get("continue-on-error")


def drive(child, timeout=5):
    return subprocess.run(
        [sys.executable, ROOT / "script/ci/tui_drive.py", "--timeout", str(timeout),
         sys.executable, "-c", child],
        capture_output=True, text=True, timeout=timeout + 5, check=False,
    )


@pytest.mark.parametrize(("escapes", "status"), [(1, 0), (2, 7)])
def test_driver_sends_escape_on_menu_and_propagates_child_status(escapes, status):
    child = (
        "import os, sys, tty\n"
        "tty.setraw(0)\n"
        "assert os.get_terminal_size(0).lines >= 24\n"
        "print('IMAGE_NAME detection rules', flush=True)\n"
        "terminal = os.open('/dev/tty', os.O_RDONLY)\n"
        f"for _ in range({escapes}): assert os.read(terminal, 1) == b'\\x1b'\n"
        f"sys.exit({status})"
    )
    result = drive(child)
    assert result.returncode == status, result.stderr


@pytest.mark.parametrize("message", ["loading", "IMAGE_NAME detection rules"])
def test_driver_times_out_waiting_for_menu_or_exit(message):
    result = drive(f"import time; print({message!r}, flush=True); time.sleep(30)", timeout=1)
    assert result.returncode == 124, result.stderr


def test_driver_rejects_a_successful_child_that_never_displayed_the_menu():
    result = drive("print('loading')")
    assert result.returncode == 1
    assert "menu" in result.stderr
