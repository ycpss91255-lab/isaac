import os
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.stream
ROOT = Path(__file__).resolve().parents[3]
GATEWAY_IP = ".".join(("192", "0", "2", "1"))
ANY_IPV4 = ".".join(("0",) * 4)
LAN_IP = ".".join(("192", "0", "2", "17"))


@pytest.fixture
def checkout(tmp_path):
    shutil.copytree(ROOT / "framework/isaac_devkit", tmp_path / "framework/isaac_devkit")
    shutil.copytree(ROOT / "script/local", tmp_path / "script/local")
    shutil.copytree(ROOT / "config", tmp_path / "config", ignore=shutil.ignore_patterns("config.local.toml"))
    shutil.copy(ROOT / "justfile", tmp_path)
    (tmp_path / "ip").write_text(f"""#!/bin/sh
case "$*" in
    *default) echo 'default via {GATEWAY_IP} dev eth1' ;;
    *eth1*) echo '2: eth1 inet {LAN_IP}/24' ;;
esac
""")
    loopback = ".".join(("127", "0", "0", "1"))
    (tmp_path / "docker").write_text(f"#!/bin/sh\nprintf 'cc-test\\t{loopback}:%s->80/%s\\tother\\n' \"$BUSY\" \"$PROTO\"\n")
    for name in ("docker", "ip"):
        (tmp_path / name).chmod(0o755)
    return tmp_path


@pytest.mark.parametrize("field,kind", [("serve_port", socket.SOCK_STREAM),
                                        ("signal_port", socket.SOCK_STREAM),
                                        ("media_port", socket.SOCK_DGRAM)])
def test_conflict_report_and_start_guard(checkout, field, kind):
    with socket.socket(type=kind) as sock:
        sock.bind(("", 0))
        port = sock.getsockname()[1]
        if kind == socket.SOCK_STREAM:
            sock.listen()
        other = "signal_port" if kind == socket.SOCK_DGRAM else "media_port"
        override = checkout / "ports.toml"
        override.write_text(f"[stream]\n{field}={port}\n{other}={port}")
        env = dict(os.environ, PATH=f"{checkout}:{os.environ['PATH']}", BUSY=str(port),
                   PROTO="udp" if kind == socket.SOCK_DGRAM else "tcp", ISAAC_CONFIG=str(override))
        base = ["python3", "-B", "script/local/stream/settings.py"]
        before = set(checkout.rglob("*"))
        report = subprocess.run([*base, "check"], cwd=checkout, env=env, capture_output=True, text=True)
        assert report.returncode != 0, report.stdout
        assert set(checkout.rglob("*")) == before
        assert LAN_IP in report.stdout
        rows = {line.split()[0]: line.split() for line in report.stdout.splitlines() if line.strip()}
        assert rows[field][1:4] == [str(port), "no", "cc-test"]
        assert 1 <= int(rows[field][4]) <= 65535 and int(rows[field][4]) != port
        assert rows[other][1:3] == [str(port), "yes"]
        assert all(key in rows for key in ("ui", "startup_timeout_s", "public_ip"))
        start = subprocess.run([*base, "preflight"], cwd=checkout, env=env, capture_output=True, text=True)
        assert start.returncode != 0
        for detail in (field, str(port), "cc-test", "just docker stop", "config/config.local.toml"):
            assert detail in start.stderr


def test_missing_default_route_requires_explicit_host(checkout):
    ip = checkout / "ip"
    ip.write_text("#!/bin/sh\nexit 0\n")
    env = dict(os.environ, PATH=f"{checkout}:{os.environ['PATH']}")
    helper = ["python3", "-B", "script/local/stream/settings.py", "viewer"]
    result = subprocess.run(helper, cwd=checkout, env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "default-route IPv4" in result.stderr and "config/config.local.toml" in result.stderr
    (checkout / "config/config.local.toml").write_text('[stream]\npublic_ip="lab.example"')
    result = subprocess.run(helper, cwd=checkout, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split()[0] == "lab.example"


def test_docker_published_tcp_port_conflicts_even_without_userland_proxy(monkeypatch, capsys):
    import runpy
    from types import SimpleNamespace

    inspect = runpy.run_path(str(ROOT / "script/local/stream/settings.py"))["inspect_ports"]
    namespace = inspect.__globals__
    monkeypatch.setitem(namespace, "command_output",
                        lambda *args: f"cc-viewer\t{ANY_IPV4}:5173->80/tcp\tdemo" if args[:2] == ("docker", "ps") else "")
    monkeypatch.setitem(namespace, "bind_port", lambda port, kind: port or 55000)
    settings = SimpleNamespace(stream_serve_port=5173, stream_signal_port=49100, stream_media_port=47998)
    assert not inspect(settings, False)
    message = capsys.readouterr().err
    assert all(part in message for part in ("cc-viewer", "just docker stop", "serve_port", "5173"))


@pytest.mark.parametrize("process,owner,expected,stop", [
    ("python", "", "python(pid=123)", False),
    ("kit", "checkout", "checkout-stream", True),
    ("kit", "other", "other-stream", False),
])
def test_listener_pid_identifies_host_process_or_compose_owner(monkeypatch, process, owner, expected, stop):
    import runpy

    holder = runpy.run_path(str(ROOT / "script/local/stream/settings.py"))["port_holder"]
    monkeypatch.setenv("PROJECT_NAME", "checkout")
    def output(*args):
        if args[0] == "ss":
            return f'LISTEN users:(("{process}",pid=123,fd=4))'
        return "PID\n123" if owner else ""
    monkeypatch.setitem(holder.__globals__, "command_output", output)
    containers = f"{owner}-stream\t\t{owner}" if owner else ""
    assert holder(49100, socket.SOCK_STREAM, containers, True) == (expected, stop)


def test_port_suggestion_avoids_other_settings_and_docker_reservations(monkeypatch, capsys):
    import runpy
    from types import SimpleNamespace

    inspect = runpy.run_path(str(ROOT / "script/local/stream/settings.py"))["inspect_ports"]
    published = f"cc-viewer\t{ANY_IPV4}:5173->80/tcp, {ANY_IPV4}:5200->80/tcp\tdemo"
    monkeypatch.setitem(inspect.__globals__, "command_output", lambda *args: published)
    candidates = iter([49100, 5200, 55000])
    monkeypatch.setitem(inspect.__globals__, "bind_port", lambda port, kind: port or next(candidates))
    settings = SimpleNamespace(stream_serve_port=5173, stream_signal_port=49100, stream_media_port=47998)
    assert not inspect(settings, True)
    assert "serve_port 5173 no cc-viewer 55000" in capsys.readouterr().out


def test_just_check_reports_all_settings_then_fails_on_unusable_config(checkout):
    (checkout / "setup.local.toml").write_text('[environment]\nenv_12="ISAAC_CONFIG=lab.toml"')
    (checkout / "lab.toml").write_text('[stream]\nserve_port=21212\nsignal_port=21212')
    env = dict(os.environ, PATH=f"{checkout}:{os.environ['PATH']}")
    before = set(checkout.rglob("*"))
    result = subprocess.run(["just", "stream", "check"], cwd=checkout, env=env,
                            capture_output=True, text=True)
    assert result.returncode != 0
    for key in ("serve_port", "signal_port", "media_port", "public_ip", "ui", "startup_timeout_s"):
        assert key in result.stdout
    assert "signal_port 21212 no" in result.stdout
    assert str(checkout / "lab.toml") in result.stderr
    assert set(checkout.rglob("*")) == before
