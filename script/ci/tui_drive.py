"""Cancel the setup editor after its main menu appears on a controlling terminal."""

import argparse
import errno
import fcntl
import os
import pty
import select
import signal
import struct
import subprocess
import sys
import termios
import time


def claim_terminal():
    """Give the new session a controlling terminal so dialog can open /dev/tty."""
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


def drive(command, timeout):
    master, slave = pty.openpty()
    with os.fdopen(master, "rb", buffering=0) as terminal:
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 100, 0, 0))
            child = subprocess.Popen(
                command, stdin=slave, stdout=slave, stderr=slave,
                env={**os.environ, "TERM": "xterm", "SETUP_LANG": "en"},
                start_new_session=True, preexec_fn=claim_terminal,
            )
        finally:
            os.close(slave)

        deadline = time.monotonic() + timeout
        output = b""
        sent_escape = False
        retry_at = None
        try:
            while True:
                now = time.monotonic()
                if now >= deadline:
                    raise TimeoutError
                if retry_at is not None and now >= retry_at:
                    # Some backends wait for a second key after an isolated ESC.
                    os.write(master, b"\x1b")
                    retry_at = None
                wake_at = deadline if retry_at is None else min(retry_at, deadline)
                if not select.select([terminal], [], [], wake_at - now)[0]:
                    continue
                try:
                    chunk = terminal.read(4096)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break  # Linux reports EIO when the last slave closes.
                if not chunk:
                    break
                output = (output + chunk)[-8192:]
                if not sent_escape and b"IMAGE_NAME detection rules" in output:
                    os.write(master, b"\x1b")
                    sent_escape = True
                    retry_at = time.monotonic() + 1
            status = child.wait(timeout=max(0, deadline - time.monotonic()))
            if status or not sent_escape:
                print(f"Setup menu exited with status {status}, output {output!r}", file=sys.stderr)
                return (128 - status if status < 0 else status) or 1
            return 0
        except (TimeoutError, subprocess.TimeoutExpired):
            print(f"Timed out waiting for setup menu or exit, output {output!r}", file=sys.stderr)
            return 124
        finally:
            if child.returncode is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command:
        parser.error("a command is required")
    sys.exit(drive(args.command, args.timeout))
