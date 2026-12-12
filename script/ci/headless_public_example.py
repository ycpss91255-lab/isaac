"""Verify the public Nova Carter example with the README's CLI command."""

import json
import math
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path


EXPECTED = {"joint_state", "rgb", "imu", "lidar_3d", "lidar_2d", "depth"}


def has_sample(record):
    kind = record["kind"]
    if kind == "depth":
        return record.get("status") == "無此輸出"
    if "stamp" not in record:
        return False
    if kind == "joint_state":
        names = record["names"]
        positions = record["positions"]
        return bool(names) and len(names) == len(positions) and all(map(math.isfinite, positions))
    if kind == "imu":
        return all(
            len(record[field]) == 3 and all(map(math.isfinite, record[field]))
            for field in ("lin_acc", "ang_vel")
        )
    return record["count"] > 0 and all(math.isfinite(record[field]) for field in ("min", "max"))


def read_example():
    readme = Path("README.md").read_text(encoding="utf-8")
    example = readme.split("\n## Example: official NVIDIA robot\n", 1)[1].split("\n## ", 1)[0]
    command, = (shlex.split(line) for line in example.splitlines() if line.startswith("just run scene "))
    return command


def stop_scene(scene):
    if scene.poll() is None:
        os.killpg(scene.pid, signal.SIGINT)
    try:
        return scene.wait(timeout=30)
    except subprocess.TimeoutExpired:
        os.killpg(scene.pid, signal.SIGKILL)
        scene.wait()
        raise RuntimeError("Nova Carter scene did not stop after SIGINT") from None


def check_scene(log, command):
    pending = set(EXPECTED)
    summary = False
    deadline = time.monotonic() + 300
    with log.open("w", encoding="utf-8") as output, log.open(encoding="utf-8") as reader:
        with subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT, start_new_session=True) as scene:
            try:
                while time.monotonic() < deadline:
                    offset = reader.tell()
                    line = reader.readline()
                    if not line.endswith("\n"):
                        reader.seek(offset)
                        if scene.poll() is not None:
                            raise RuntimeError(f"Nova Carter exited before capture (exit {scene.returncode})")
                        time.sleep(0.2)
                        continue
                    if line.startswith("[isaac_driver] scene ") and "playing=True" in line:
                        summary = True
                    if line.startswith('{"kind":'):
                        record = json.loads(line)
                        kind = record["kind"]
                        if kind in pending and has_sample(record):
                            pending.remove(kind)
                    if summary and not pending:
                        break
                else:
                    raise RuntimeError(f"Timed out loading Nova Carter or waiting for samples: {sorted(pending)}")
            finally:
                exit_code = stop_scene(scene)
    if exit_code != 130:
        raise RuntimeError(f"Expected exit 130 after SIGINT, got {exit_code}")


if __name__ == "__main__":
    log_path = Path(sys.argv[1])
    try:
        check_scene(log_path, read_example())
    finally:
        if log_path.exists():
            print(log_path.read_text(encoding="utf-8", errors="replace")[-8000:])
