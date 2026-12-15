import argparse
import json
import os
import signal
import subprocess
import time
from pathlib import Path


OUTPUTS = ("joint_state", "rgb", "depth", "imu", "lidar_3d", "lidar_2d")


def observe(log, usd, mounted, command=None):
    if command is None:
        command = ["just", "run", "scene", usd]
        if mounted:
            command.extend(("--ground", "--outputs", ",".join(OUTPUTS)))
    missing = set(OUTPUTS) if mounted else set()
    playing = False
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
                            raise RuntimeError(f"Scene exited before playback verification (exit {scene.returncode})")
                        time.sleep(0.2)
                        continue
                    if line.startswith("[isaac_driver] scene ") and f"usd={usd} " in line and "playing=True" in line:
                        playing = not mounted or "defaultPrim=/MountedFixture " in line
                    if mounted and line.startswith('{"kind":'):
                        record = json.loads(line)
                        kind = record["kind"]
                        if kind == "rgb":
                            if record.get("prim") == "/MountedFixture/PayloadCamera" and record.get("count", 0) > 0:
                                missing.discard(kind)
                        elif record.get("status") == "無此輸出":
                            missing.discard(kind)
                    if playing and not missing:
                        break
                else:
                    raise RuntimeError(f"Scene verification timed out (playing={playing}, missing={sorted(missing)})")
            finally:
                if scene.poll() is None:
                    os.killpg(scene.pid, signal.SIGINT)
                try:
                    scene.wait(timeout=120)
                except subprocess.TimeoutExpired:
                    os.killpg(scene.pid, signal.SIGKILL)
                    scene.wait()
                    raise RuntimeError("Scene did not stop within 120 seconds after SIGINT") from None
    if scene.returncode != 130:
        raise RuntimeError(f"Expected exit 130 after SIGINT, got {scene.returncode}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Observe a README scene and stop it with the same signal as Ctrl+C.",
    )
    parser.add_argument("log", type=Path)
    parser.add_argument("usd")
    parser.add_argument("--mounted", action="store_true")
    parser.add_argument("command", nargs="*", help="Scene command after --")
    args = parser.parse_args()
    try:
        observe(args.log, args.usd, args.mounted, args.command or None)
    finally:
        if args.log.exists():
            print(args.log.read_text(encoding="utf-8", errors="replace")[-8000:])
