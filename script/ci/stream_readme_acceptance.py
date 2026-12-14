"""Wait for the README command to print the viewer's actual address."""

import errno
import os
import socket
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit


def normal_launch_mode():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("0.0.0.0", 5173))
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            return "normal-busy"
    return "normal"


def viewer_url(log, pid, mode):
    deadline = time.monotonic() + 300
    with log.open(encoding="utf-8", errors="replace") as reader:
        while time.monotonic() < deadline:
            offset = reader.tell()
            line = reader.readline()
            if not line.endswith("\n"):
                os.kill(pid, 0)
                reader.seek(offset)
                time.sleep(0.2)
                continue
            if line.startswith("Viewer: "):
                url = line.removeprefix("Viewer: ").strip()
                address = urlsplit(url)
                if address.scheme != "http" or not address.hostname or not address.port:
                    raise ValueError(f"Invalid viewer URL: {url}")
                if mode == "normal" and address.port != 5173:
                    # Another process may have taken 5173 since the pre-launch probe.
                    mode = normal_launch_mode()
                if (address.port == 5173) != (mode == "normal"):
                    raise ValueError(f"Unexpected viewer port for {mode} launch: {url}")
                return url
    raise RuntimeError(f"Timed out waiting for Viewer: in {log}")


if __name__ == "__main__":
    if sys.argv[1:] == ["--normal-launch-mode"]:
        print(normal_launch_mode())
    else:
        print(viewer_url(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]))
