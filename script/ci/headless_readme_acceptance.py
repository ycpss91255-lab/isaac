import argparse
import json
import os
import signal
import subprocess
import time
from pathlib import Path

from value_change import (
    FRONT_LIDAR, KINDS, README_SOURCE_COUNTS, WHEEL_MIN_SAMPLES, WHEEL_MIN_SPAN_SECONDS,
    analyze, analyze_wheels, check_stamps_increase, depth_unavailable, streams,
)


OUTPUTS = ("joint_state", "rgb", "depth", "imu", "lidar_3d", "lidar_2d")
CAMERA = "/MountedFixture/PayloadCamera"


def enough_samples(records, mounted, values=True):
    if values == "wheels":
        return any(
            len(samples) >= WHEEL_MIN_SAMPLES and samples[-1]["stamp"] - samples[0]["stamp"] >= WHEEL_MIN_SPAN_SECONDS
            for samples in streams(records, "joint_state").values()
        )
    if mounted:
        return len(streams(records, "rgb").get(CAMERA, [])) >= 2
    if not records or records[-1]["kind"] != "joint_state" or not depth_unavailable(records):
        return False
    for kind in KINDS:
        groups = streams(records, kind)
        minimum = 4 if kind == "joint_state" else 2
        if not groups or any(len(samples) < minimum for samples in groups.values()):
            return False
        if kind in README_SOURCE_COUNTS and len(groups) < README_SOURCE_COUNTS[kind]:
            return False
        if kind in ("lidar_3d", "lidar_2d"):
            required = groups if kind == "lidar_3d" else (FRONT_LIDAR,)
            for prim in required:
                if not any(isinstance(s.get("count"), int) and s["count"] > 0 for s in groups.get(prim, [])):
                    return False
    return True


def verify_values(records, mounted, values=True):
    try:
        if values == "wheels":
            return analyze_wheels(records)
        if mounted:
            return [check_stamps_increase(records, "rgb", CAMERA)]
        return analyze(records)
    except ValueError as error:
        raise RuntimeError(str(error)) from error


def observe(log, usd, mounted, command=None, *, values=False):
    if command is None:
        command = ["just", "run", "scene", usd]
        if mounted:
            command.extend(("--ground", "--outputs", ",".join(OUTPUTS)))
    missing = set(OUTPUTS) if mounted else set()
    playing = False
    records = []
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
                            if values:
                                verify_values(records, mounted, values)
                            raise RuntimeError(f"Scene exited before playback verification (exit {scene.returncode})")
                        time.sleep(0.2)
                        continue
                    if line.startswith("[isaac_driver] scene ") and f"usd={usd} " in line and "playing=True" in line:
                        playing = not mounted or "defaultPrim=/MountedFixture " in line
                    if (mounted or values) and line.startswith('{"kind":'):
                        record = json.loads(line)
                        if values and (not mounted or record.get("count", 0) > 0):
                            records.append(record)
                        kind = record["kind"]
                        if kind == "rgb":
                            if record.get("prim") == CAMERA and record.get("count", 0) > 0:
                                missing.discard(kind)
                        elif record.get("status") == "無此輸出":
                            missing.discard(kind)
                    if playing and not missing:
                        if values:
                            if not enough_samples(records, mounted, values):
                                continue
                            print("\n".join(verify_values(records, mounted, values)))
                        break
                else:
                    if values:
                        verify_values(records, mounted, values)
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
    parser.add_argument("--values", action="store_true")
    parser.add_argument("--wheels", action="store_true")
    parser.add_argument("command", nargs="*", help="Scene command after --")
    args = parser.parse_args()
    try:
        observe(args.log, args.usd, args.mounted, args.command or None, values="wheels" if args.wheels else args.values)
    finally:
        if args.log.exists():
            print(args.log.read_text(encoding="utf-8", errors="replace")[-8000:])
