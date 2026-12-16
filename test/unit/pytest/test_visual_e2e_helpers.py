import errno
import socket
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.core

@pytest.fixture
def ports(monkeypatch, load_ci_script):
    monkeypatch.setenv("GITHUB_RUN_ID", "17")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    monkeypatch.setenv("STREAM_PORT_SEED", "isaac-visual-17-2")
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


def test_jobs_of_one_run_select_disjoint_ports(ports, monkeypatch):
    monkeypatch.setattr(ports, "port_available", lambda port: True)
    monkeypatch.setenv("STREAM_PORT_SEED", "isaac-visual-17-2")
    visual = ports.select_ports()
    monkeypatch.setenv("STREAM_PORT_SEED", "isaac-streamreadme-17-2")
    readme = ports.select_ports()
    assert not set(visual) & set(readme)
    monkeypatch.setenv("STREAM_PORT_SEED", "isaac-visual-17-2")
    assert ports.select_ports() == visual


def test_stream_jobs_never_overlap_across_many_runs(ports, monkeypatch):
    monkeypatch.setattr(ports, "port_available", lambda port: True)
    for run_id in range(1, 3001):
        monkeypatch.setenv("GITHUB_RUN_ID", str(run_id))
        picked = []
        for job in ("isaac-streamreadme", "isaac-visual"):
            monkeypatch.setenv("STREAM_PORT_SEED", f"{job}-{run_id}-1")
            picked.append(set(ports.select_ports()))
        assert not picked[0] & picked[1], run_id


def test_unknown_job_seed_is_rejected(ports, monkeypatch):
    monkeypatch.setenv("STREAM_PORT_SEED", "isaac-other-17-2")
    with pytest.raises(ValueError, match="isaac-visual"):
        ports.select_ports()


def test_missing_job_seed_is_rejected_with_a_named_error(ports, monkeypatch):
    monkeypatch.delenv("STREAM_PORT_SEED")
    with pytest.raises(ValueError, match="STREAM_PORT_SEED"):
        ports.select_ports()


def test_ports_held_by_another_job_are_skipped(ports, monkeypatch):
    monkeypatch.setattr(ports, "port_available", lambda port: True)
    other = ports.select_ports()
    monkeypatch.setattr(ports, "port_available", lambda port: port not in other)
    monkeypatch.setenv("STREAM_PORT_SEED", "isaac-visual-17-2")
    assert not set(ports.select_ports()) & set(other)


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
