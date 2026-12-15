import errno
import os
import random
import socket


def port_available(port):
    try:
        for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
            with socket.socket(type=kind) as sock:
                sock.bind(("0.0.0.0", port))
    except OSError as error:
        if error.errno == errno.EADDRINUSE:
            return False
        raise
    return True


def select_ports():
    candidates = list(range(16000, 32000))
    seed = f"{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
    random.Random(seed).shuffle(candidates)
    free = (port for port in candidates if port_available(port))
    ports = []
    for name in ("signal_port", "media_port", "serve_port", "http_port"):
        port = next(free, None)
        if port is None:
            raise ValueError(f"no available port for {name}")
        ports.append(port)
    return ports


if __name__ == "__main__":
    try:
        print(*select_ports())
    except (ValueError, OSError) as error:
        raise SystemExit(f"port preflight failed: {error}") from error
