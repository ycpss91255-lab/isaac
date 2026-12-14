import errno
import socket
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.core

PORT_ENV = ("ISAAC_SIGNAL_PORT", "ISAAC_MEDIA_PORT", "ISAAC_API_PORT", "SERVE_PORT")


@pytest.fixture
def ports(monkeypatch, load_ci_script):
    for name in PORT_ENV:
        monkeypatch.delenv(name, raising=False)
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
    monkeypatch.setenv("ISAAC_API_PORT", str(initial[0]))
    monkeypatch.setattr(ports, "port_available", lambda port: port != initial[1])
    selected = ports.select_ports()
    assert selected[2] == initial[0]
    assert initial[1] not in selected
    assert len(set(selected)) == 4
    assert all(16000 <= p < 32000 for p in selected)


@pytest.mark.parametrize("override", ["0", "65536", "18000", "18001"])
def test_invalid_duplicate_or_busy_override_fails(ports, monkeypatch, override):
    monkeypatch.setenv("ISAAC_SIGNAL_PORT", "18000")
    monkeypatch.setenv("SERVE_PORT", override)
    monkeypatch.setattr(ports, "port_available", lambda port: port != 18001)
    with pytest.raises(ValueError, match=f"SERVE_PORT={override} is unavailable"):
        ports.select_ports()


def test_exhausted_candidates_name_the_missing_port(ports, monkeypatch):
    monkeypatch.setattr(ports, "port_available", lambda port: False)
    with pytest.raises(ValueError, match="no available port for ISAAC_SIGNAL_PORT"):
        ports.select_ports()


def test_truncated_video_frame_is_rejected(load_ci_script):
    verdict = load_ci_script("visual_e2e/verdict.py")
    red_frame = bytes([255, 0, 0, 255]) * 8
    stats = verdict.pixel_stats(red_frame)
    assert verdict.frame_passes(stats, connected=True, tracks=1, video_width=8)
    with pytest.raises(ValueError, match="expected whole RGBA pixels"):
        verdict.pixel_stats(red_frame[:-1])
