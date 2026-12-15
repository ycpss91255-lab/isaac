import errno
import json
import os
import re
import socket
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "framework"))

from isaac_devkit.config import ConfigError, load_config, parse_config_arg
from isaac_devkit.stream import lan_ip, viewer_host

PORTS = {"serve_port": socket.SOCK_STREAM, "signal_port": socket.SOCK_STREAM,
         "media_port": socket.SOCK_DGRAM}


def command_output(*args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def port_holder(port, kind, containers, occupied):
    proto = "tcp" if kind == socket.SOCK_STREAM else "udp"
    process = None
    if occupied:
        listener = command_output("ss", "-H", "-antp" if proto == "tcp" else "-anup", f"sport = :{port}")
        process = re.search(r'"([^"]+)",pid=(\d+)', listener)
    project = os.environ.get("PROJECT_NAME")
    generated = ROOT / ".env.generated"
    if not project and generated.is_file():
        match = re.search(r"^PROJECT_NAME=(.+)$", generated.read_text(), re.M)
        project = match[1] if match else None
    for line in containers.splitlines():
        name, _, info = line.partition("\t")
        ports, _, owner = info.partition("\t")
        published = re.search(rf":{port}->\d+/{proto}\b", ports)
        if published or (process and process[2] in command_output("docker", "top", name, "-eo", "pid").split()):
            return name, name.startswith("cc-") or bool(project and owner == project)
    return (f"{process[1]}(pid={process[2]})" if process else ("unknown" if occupied else "-")), False


def bind_port(port, kind):
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("", port))
        return sock.getsockname()[1]


def suggest_port(kind, containers, reserved):
    for _ in range(32):
        try:
            candidate = bind_port(0, kind)
        except OSError:
            break
        if (candidate, kind) not in reserved and port_holder(candidate, kind, containers, False)[0] == "-":
            reserved.add((candidate, kind))
            return candidate
    return "unavailable"


def inspect_ports(settings, report):
    ok = True
    used = {}
    reserved = {(getattr(settings, f"stream_{key}"), kind) for key, kind in PORTS.items()}
    containers = command_output("docker", "ps", "--format",
                                '{{.Names}}\t{{.Ports}}\t{{.Label "com.docker.compose.project"}}')
    for key, kind in PORTS.items():
        port = getattr(settings, f"stream_{key}")
        suggested = "-"
        try:
            bind_port(port, kind)
        except OSError as error:
            if error.errno == errno.EADDRINUSE:
                holder, stop = port_holder(port, kind, containers, True)
            else:
                holder, stop = error.strerror or str(error), False
        else:
            holder, stop = port_holder(port, kind, containers, False)
            holder = used.get((port, kind), holder)
        used[port, kind] = key
        if holder != "-":
            ok = False
            if report:
                suggested = suggest_port(kind, containers, reserved)
            hint = " Run just docker stop." if stop else ""
            print(f"Port {port} unavailable ({holder}).{hint} Change [stream] {key} in "
                  "config/config.local.toml or your selected override.", file=sys.stderr)
        if report:
            print(key, port, "yes" if holder == "-" else "no", holder, suggested)
    return ok


def main(args):
    action, *options = args
    selected, rest = parse_config_arg(options)
    if rest and action in ("run", "check"):
        raise ConfigError(f"Unexpected stream arguments: {rest!r}")
    settings = load_config(options, check_model_paths=False)
    if action == "check":
        try:
            detected = lan_ip()
        except ConfigError as exc:
            detected = "unavailable"
            if settings.stream_public_ip == "auto":
                print(exc, file=sys.stderr)
        print("Detected LAN IP:", detected)
        print("key value usable holder suggested_free_port")
        for key in ("public_ip", "ui", "startup_timeout_s"):
            value = getattr(settings, f"stream_{key}")
            usable = key != "public_ip" or value != "auto" or detected != "unavailable"
            print(key, value, "yes" if usable else "no", "-", "-")
        ports_ok = inspect_ports(settings, True)
        return 0 if ports_ok and (settings.stream_public_ip != "auto" or detected != "unavailable") else 1
    elif action == "preflight":
        viewer_host(settings)
        return 0 if inspect_ports(settings, False) else 1
    elif action == "viewer":
        print(viewer_host(settings), settings.stream_signal_port, settings.stream_media_port,
              settings.stream_serve_port, settings.stream_startup_timeout_s)
    elif action == "run":
        env = os.environ.copy()
        if selected is not None:
            env["ISAAC_CONFIG"] = str(selected)
        resolved = asdict(settings)
        resolved["stream_public_ip"] = viewer_host(settings)
        subprocess.run(["./script/run.sh", "-t", "stream", "-d"], env=env, check=True)
        os.execv("./script/exec.sh", ["./script/exec.sh", "-t", "stream", "python3", "-m",
                                      "isaac_devkit.launch_kit", "--resolved-stream", json.dumps(resolved)])
    else:
        raise ConfigError(f"Unknown stream command {action!r}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ConfigError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
