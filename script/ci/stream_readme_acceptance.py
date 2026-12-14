"""Wait for the README command to print the viewer's actual address."""

import errno
import os
import socket
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit


def normal_launch_mode(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("0.0.0.0", port))
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            return "normal-busy"
    return "normal"


def viewer_url(log, pid, mode, port):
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
                if mode == "normal" and address.port != port:
                    # The viewer gave up the configured port. That is only legitimate if
                    # the port was taken after the pre-launch probe, so probe it again:
                    # still free means the viewer ignored the configured port.
                    recheck = normal_launch_mode(port)
                    print(f"normal launch advertised {address.port} instead of {port}; "
                          f"recheck: {recheck}", file=sys.stderr)
                    if recheck == "normal":
                        raise ValueError(f"Unexpected viewer port for normal launch: {url}")
                    mode = "normal-busy"
                if (address.port == port) != (mode == "normal"):
                    raise ValueError(f"Unexpected viewer port for {mode} launch: {url}")
                return url
    raise RuntimeError(f"Timed out waiting for Viewer: in {log}")


if __name__ == "__main__":
    if sys.argv[1] == "--normal-launch-mode":
        print(normal_launch_mode(int(sys.argv[2])))
    else:
        print(viewer_url(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])))
