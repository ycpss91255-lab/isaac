"""Wait for the README command to print the viewer's actual address."""

import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit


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
                if (address.port == 5173) != (mode == "normal"):
                    raise ValueError(f"Unexpected viewer port for {mode} launch: {url}")
                return url
    raise RuntimeError(f"Timed out waiting for Viewer: in {log}")


if __name__ == "__main__":
    print(viewer_url(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]))
