import errno
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.core


@pytest.mark.parametrize(("error", "expected"), [(None, "normal"), (errno.EADDRINUSE, "normal-busy")])
def test_launch_mode_probes_default_port(monkeypatch, load_ci_script, error, expected):
    stream = load_ci_script("stream_readme_acceptance.py")
    sock = MagicMock()
    bind = sock.return_value.__enter__.return_value.bind
    if error:
        bind.side_effect = OSError(error, "busy")
    monkeypatch.setattr(stream.socket, "socket", sock)
    assert stream.normal_launch_mode() == expected
    bind.assert_called_once_with(("0.0.0.0", 5173))


def test_viewer_waits_for_complete_line_then_rechecks_port(tmp_path, monkeypatch, load_ci_script):
    stream = load_ci_script("stream_readme_acceptance.py")
    log = tmp_path / "stream.log"
    log.write_text("Starting stream\nViewer: http://localhost:4")

    def finish_line(_):
        with log.open("a") as writer:
            writer.write("9123\n")

    sleep = MagicMock(side_effect=finish_line)
    monkeypatch.setattr(stream.time, "sleep", sleep)
    monkeypatch.setattr(stream, "normal_launch_mode", lambda: "normal-busy")
    assert stream.viewer_url(log, stream.os.getpid(), "normal") == "http://localhost:49123"
    sleep.assert_called_once()


@pytest.mark.parametrize(("url", "error"), [
    ("https://localhost:49123", "Invalid viewer URL"),
    ("http://localhost:5173", "Unexpected viewer port for fallback launch"),
])
def test_fallback_requires_valid_alternate_url(tmp_path, load_ci_script, url, error):
    stream = load_ci_script("stream_readme_acceptance.py")
    log = tmp_path / "stream.log"
    log.write_text(f"Viewer: {url}\n")
    with pytest.raises(ValueError, match=error):
        stream.viewer_url(log, stream.os.getpid(), "fallback")
