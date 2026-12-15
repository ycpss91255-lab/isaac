import errno
import socket
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.core

@pytest.fixture
def ports(monkeypatch, load_ci_script):
    monkeypatch.setenv("GITHUB_RUN_ID", "17")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    return load_ci_script("visual_e2e/ports.py")


@pytest.mark.parametrize(("bind_error", "available"), [(None, True), (errno.EADDRINUSE, False)])
def test_availability_requires_both_tcp_and_udp(ports, monkeypatch, bind_error, available):
    tcp, udp = MagicMock(), MagicMock()
    if bind_error:
        udp.bind.side_effect = OSError(bind_error, "occupied")
    sockets = MagicMock(side_effect=[tcp, udp])
    for sock in (tcp, udp):
        sock.__enter__.return_value = sock
    monkeypatch.setattr(socket, "socket", sockets)
    assert ports.port_available(18000) is available
    assert [call.kwargs["type"] for call in sockets.call_args_list] == [
        socket.SOCK_STREAM, socket.SOCK_DGRAM,
    ]
    for sock in (tcp, udp):
        sock.bind.assert_called_once_with(("0.0.0.0", 18000))


def test_port_selection_is_repeatable_and_respects_reservations(ports, monkeypatch):
    monkeypatch.setattr(ports, "port_available", lambda port: True)
    initial = ports.select_ports()
    assert ports.select_ports() == initial
    monkeypatch.setattr(ports, "port_available", lambda port: port != initial[1])
    selected = ports.select_ports()
    assert initial[1] not in selected
    assert len(selected) == 4
    assert len(set(selected)) == 4
    assert all(16000 <= p < 32000 for p in selected)


def test_exhausted_candidates_name_the_missing_port(ports, monkeypatch):
    monkeypatch.setattr(ports, "port_available", lambda port: False)
    with pytest.raises(ValueError, match="no available port for signal_port"):
        ports.select_ports()


def test_truncated_video_frame_is_rejected(load_ci_script):
    verdict = load_ci_script("visual_e2e/verdict.py")
    red_frame = bytes([255, 0, 0, 255]) * 8
    stats = verdict.pixel_stats(red_frame)
    assert verdict.frame_passes(stats, connected=True, tracks=1, video_width=8)
    with pytest.raises(ValueError, match="expected whole RGBA pixels"):
        verdict.pixel_stats(red_frame[:-1])
