"""Exercise image ownership and exit status at the GUI runner's Docker CLI."""

import os
from pathlib import Path
import subprocess

import pytest

pytestmark = pytest.mark.gui
RUNNER = Path(__file__).resolve().parents[3] / "script/ci/gui_runtime.sh"


@pytest.mark.parametrize(
    ("outcome", "expected_status"),
    [("0", 0), ("42", 42), ("INT", 130), ("TERM", 143)],
)
def test_removes_only_this_runs_images(tmp_path, monkeypatch, outcome, expected_status):
    docker = tmp_path / "docker"
    docker.write_text("""#!/usr/bin/env bash
set -eu
case "$1" in
  build)
    while [[ "$1" != --tag ]]; do shift; done
    echo "$2" >> "$STATE/built"
    touch "$STATE/$2"
    ;;
  run)
    case "$OUTCOME" in
      INT|TERM) kill -s "$OUTCOME" 0 ;;
      *) exit "$OUTCOME" ;;
    esac
    ;;
  rmi)
    shift
    printf '%s\\n' "$@" >> "$STATE/removed"
    for tag in "$@"; do rm -- "$STATE/$tag"; done
    ;;
  *) echo "$1" >> "$STATE/unexpected"; exit 2 ;;
esac
""")
    docker.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("STATE", str(tmp_path))
    monkeypatch.setenv("OUTCOME", outcome)
    other_run = tmp_path / "cc-gui-other-1:test"
    other_run.touch()

    # The stub sends a real signal to the runner and its foreground child.
    result = subprocess.run([RUNNER], start_new_session=True, timeout=10, check=False)

    built = (tmp_path / "built").read_text().splitlines()
    assert sorted(tag.partition(":")[2] for tag in built) == ["gui", "test"]
    assert all(tag.startswith("cc-") for tag in built)
    assert not [tag for tag in built if (tmp_path / tag).exists()]
    assert sorted((tmp_path / "removed").read_text().splitlines()) == sorted(built)
    assert other_run.exists()
    assert not (tmp_path / "unexpected").exists()
    assert result.returncode == expected_status
