import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.stream
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def stream_checkout(tmp_path):
    shutil.copyfile(ROOT / "justfile", tmp_path / "justfile")
    script = tmp_path / "script"
    shutil.copytree(ROOT / "script/local", script / "local")
    shutil.copytree(ROOT / "script/hooks/post", script / "hooks/post")
    shutil.copyfile(ROOT / "script/host_yaml.sh", script / "host_yaml.sh")
    (tmp_path / "config").mkdir()
    (tmp_path / ".env.generated").write_text(
        "USER_NAME=alice\nIMAGE_NAME=sim\nPROJECT_NAME=local-sim-demo\n"
    )
    for path, body in (
        (script / "run.sh", 'exec bash script/hooks/post/run.sh "$@"'),
        (script / "exec.sh", 'echo "foreground $*"'),
        (tmp_path / "docker", """
case "$1" in
    run) touch viewer-started ;;
    logs)
        test -f viewer-started && test "$2" = alice-sim-owv-demo || exit 1
        echo ' UPDATE  The latest version of `serve` is 14.2.8'
        if test -f viewer-polled && test -n "$LOG_PORT"; then
            echo " INFO  Accepting connections at http://localhost:$LOG_PORT"
        fi
        touch viewer-polled ;;
    image|rm|cp) ;;
    *) exit 1 ;;
esac"""),
    ):
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)
    return tmp_path


def launch_stream(checkout, port, timeout):
    return subprocess.run(
        ["just", "run", "stream"], cwd=checkout,
        env={
            "PATH": f"{checkout}:{os.environ['PATH']}", "LOG_PORT": port,
            "VIEWER_URL_TIMEOUT": str(timeout),
        },
        capture_output=True, text=True, timeout=10,
    )


@pytest.mark.skipif(shutil.which("just") is None, reason="requires the just executable")
@pytest.mark.parametrize(("port", "public_ip"), [
    ("5173", ""), ("35389", ""), ("35389", "viewer.example.org"),
], ids=["default-port", "busy-port", "public-host"])
def test_stream_prints_listening_url_before_foreground(stream_checkout, port, public_ip):
    if public_ip:
        (stream_checkout / "config/host.yaml").write_text(f"network:\n  public_ip: {public_ip}\n")
    result = launch_stream(stream_checkout, port, 5)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-2:] == [
        f"Viewer: http://{public_ip or 'localhost'}:{port}",
        "foreground -t stream /usr/local/bin/runheadless-host-config.sh",
    ]


@pytest.mark.skipif(shutil.which("just") is None, reason="requires the just executable")
def test_viewer_timeout_reports_error_and_starts_foreground(stream_checkout):
    result = launch_stream(stream_checkout, "", 1)
    assert result.returncode == 0, result.stderr
    assert "timed out" in result.stderr.lower()
    assert "alice-sim-owv-demo" in result.stderr
    assert "Viewer:" not in result.stdout
    assert "foreground -t stream /usr/local/bin/runheadless-host-config.sh" in result.stdout
