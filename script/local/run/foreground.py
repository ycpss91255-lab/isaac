import os
import signal
import subprocess
import sys


def run(owner: int, command: list[str]) -> int:
    interrupted = 0

    def stop(signum, _frame):
        nonlocal interrupted
        interrupted = signum

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    with subprocess.Popen(command, stdin=subprocess.PIPE, start_new_session=True) as child:
        while not interrupted and os.getppid() == owner:
            try:
                return child.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                continue
        try:
            child.stdin.write(b"\n")
            child.stdin.close()
        except BrokenPipeError:
            pass
        child.wait()
    return 128 + (interrupted or signal.SIGTERM)


if __name__ == "__main__":
    sys.exit(run(int(sys.argv[1]), sys.argv[2:]))
