import os
import signal
import subprocess
import sys
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.core


def test_runner_preserves_arguments_and_captures_case_output(tmp_path, monkeypatch, load_ci_script):
    watchdog = load_ci_script("bucket_watchdog.py")
    runner = tmp_path / "runner.py"
    report = tmp_path / "result"
    runner.write_text(
        "import subprocess, sys\n"
        "from pathlib import Path\n"
        "case = subprocess.run([sys.executable, '-c', 'print(input().upper())'],\n"
        "                      input='sample', text=True, capture_output=True, check=True)\n"
        "Path(sys.argv[1]).write_text(case.stdout)\n"
    )
    monkeypatch.setattr(sys, "argv", ["watchdog", str(runner), str(report)])
    monkeypatch.setattr(sys, "path", sys.path.copy())
    with patch.object(subprocess, "run"):
        watchdog.main()
    assert report.read_text() == "SAMPLE\n"


def test_watchdog_kills_case_at_configured_limit(monkeypatch, load_ci_script):
    watchdog = load_ci_script("bucket_watchdog.py")
    monkeypatch.setenv("CASE_TIMEOUT_SECONDS", "0")
    with patch.object(os, "killpg", wraps=os.killpg) as killpg:
        with pytest.raises(subprocess.TimeoutExpired):
            watchdog._run_case([sys.executable, "-c", "import time; time.sleep(10)"], timeout=60)
    killpg.assert_called_once()
    assert killpg.call_args.args[1] == signal.SIGKILL


def test_watchdog_propagates_case_failure(load_ci_script):
    watchdog = load_ci_script("bucket_watchdog.py")
    with pytest.raises(subprocess.CalledProcessError) as exc:
        watchdog._run_case([sys.executable, "-c", "raise SystemExit(23)"], check=True)
    assert exc.value.returncode == 23


@pytest.mark.parametrize("options", [
    {"stdin": subprocess.PIPE, "input": b"case"},
    {"capture_output": True, "stderr": subprocess.STDOUT},
])
def test_watchdog_rejects_conflicting_redirections(load_ci_script, options):
    watchdog = load_ci_script("bucket_watchdog.py")
    with pytest.raises(ValueError, match="(stdin and input|capture_output conflicts)"):
        watchdog._run_case(["unused"], **options)
