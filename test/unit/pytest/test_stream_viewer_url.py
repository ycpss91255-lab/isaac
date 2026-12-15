from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.core


def test_viewer_waits_for_complete_line_with_configured_port(tmp_path, monkeypatch, load_ci_script):
    stream = load_ci_script("stream_readme_acceptance.py")
    log = tmp_path / "stream.log"
    log.write_text("Starting stream\nViewer: http://localhost:4")

    def finish_line(_):
        with log.open("a") as writer:
            writer.write("9123\n")

    sleep = MagicMock(side_effect=finish_line)
    monkeypatch.setattr(stream.time, "sleep", sleep)
    assert stream.viewer_url(log, stream.os.getpid(), 49123) == "http://localhost:49123"
    sleep.assert_called_once()


@pytest.mark.parametrize(("url", "error"), [
    ("https://localhost:49123", "Invalid viewer URL"),
    ("http://localhost:5173", "Unexpected viewer port for configured serve_port"),
])
def test_viewer_requires_configured_port_and_http_url(tmp_path, load_ci_script, url, error):
    stream = load_ci_script("stream_readme_acceptance.py")
    log = tmp_path / "stream.log"
    log.write_text(f"Viewer: {url}\n")
    with pytest.raises(ValueError, match=error):
        stream.viewer_url(log, stream.os.getpid(), 49123)
