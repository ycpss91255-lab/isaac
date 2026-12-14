import sys

import pytest

pytestmark = pytest.mark.core


def test_drive_sends_escape_after_menu_appears(load_ci_script):
    tui = load_ci_script("tui_drive.py")
    child = (
        "import os, tty\n"
        "with open('/dev/tty', 'rb', buffering=0) as terminal:\n"
        "    tty.setraw(terminal)\n"
        "    print('IMAGE_NAME detection rules', flush=True)\n"
        "    raise SystemExit(0 if terminal.read(1) == b'\\x1b' else 9)\n"
    )
    assert tui.drive([sys.executable, "-c", child], timeout=5) == 0


@pytest.mark.parametrize(("status", "expected"), [(0, 1), (3, 3)])
def test_drive_reports_early_exit(load_ci_script, capsys, status, expected):
    tui = load_ci_script("tui_drive.py")
    assert tui.drive([sys.executable, "-c", f"raise SystemExit({status})"], timeout=5) == expected
    assert f"Setup menu exited with status {status}" in capsys.readouterr().err


def test_drive_reports_timeout_before_menu(load_ci_script, capsys):
    tui = load_ci_script("tui_drive.py")
    assert tui.drive([sys.executable, "-c", "import time; time.sleep(10)"], timeout=0) == 124
    assert "Timed out waiting for setup menu" in capsys.readouterr().err
