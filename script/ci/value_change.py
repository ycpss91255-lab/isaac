import argparse
import json
import math
import sys
from pathlib import Path


KINDS = ("joint_state", "imu", "lidar_2d", "lidar_3d", "rgb")
WHEELS = ("joint_wheel_left", "joint_wheel_right")


def parse_records(lines):
    return [json.loads(line) for line in lines if line.startswith('{"kind":')]


def streams(records, kind):
    groups = {}
    for record in records:
        if record["kind"] == kind and "prim" in record:
            samples = groups.setdefault(record["prim"], [])
            if "status" not in record:
                samples.append(record)
    return groups


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def check_stamps_increase(records, kind, prim, minimum=2):
    samples = streams(records, kind).get(prim, [])
    stamps = [sample.get("stamp") for sample in samples]
    if (len(stamps) < minimum or not all(map(finite, stamps))
            or any(a >= b for a, b in zip(stamps, stamps[1:]))):
        raise ValueError(f"{kind} {prim} stamps={stamps}, expected {minimum}+ strictly increasing samples")
    return f"{kind} {prim}\tstamps={stamps[0]:.6f}..{stamps[-1]:.6f} samples={len(stamps)}"


def check_imu_gravity(records):
    rows = []
    for prim, samples in streams(records, "imu").items():
        norms = []
        for sample in samples:
            for field, size in (("ang_vel", 3), ("orientation", 4)):
                vector = sample.get(field)
                if not isinstance(vector, list) or len(vector) != size or not all(map(finite, vector)):
                    raise ValueError(f"imu {prim} stamp={sample.get('stamp')} {field}={vector}")
            acc = sample.get("lin_acc")
            norm = math.hypot(*acc) if isinstance(acc, list) and len(acc) == 3 and all(map(finite, acc)) else math.nan
            if not 9.3 <= norm <= 10.3:
                raise ValueError(f"imu {prim} stamp={sample.get('stamp')} lin_acc={acc} norm={norm}")
            norms.append(norm)
        if norms:
            rows.append(f"imu {prim}\tgravity norm={min(norms):.5f}..{max(norms):.5f} m/s^2")
    if not rows:
        raise ValueError("imu gravity samples=0")
    return rows


def check_lidar(records):
    rows = []
    for kind in ("lidar_3d", "lidar_2d"):
        populated = False
        for prim, samples in streams(records, kind).items():
            scans = []
            for sample in samples:
                count, low, high = (sample.get(key) for key in ("count", "min", "max"))
                if count == 0:
                    continue
                if not (isinstance(count, int) and count > 0 and finite(low) and finite(high) and low < high):
                    raise ValueError(f"{kind} {prim} stamp={sample.get('stamp')} count={count} min={low} max={high}")
                scans.append((count, low, high))
            if scans:
                populated = True
                count, low, high = scans[-1]
                rows.append(f"{kind} {prim}\tcount={count} min={low:.5f} max={high:.5f}")
            elif kind == "lidar_3d":
                raise ValueError(f"{kind} {prim} count=0 samples={len(samples)}")
            else:
                rows.append(f"{kind} {prim}\tcount=0")
        if not populated:
            raise ValueError(f"{kind} {list(streams(records, kind))} populated scans=0")
    return rows


def check_rgb_not_flat(records):
    rows = []
    pixels = streams(records, "rgb_pixels")
    for prim, frames in streams(records, "rgb").items():
        expected = [frame["stamp"] for frame in frames]
        samples = pixels.get(prim, [])
        actual = [sample.get("stamp") for sample in samples]
        if not expected or actual != expected:
            raise ValueError(f"rgb_pixels {prim} stamps={actual}, rgb stamps={expected}")
        stds = [sample.get("std") for sample in samples]
        if not all(finite(std) and std > 1.0 for std in stds):
            raise ValueError(f"rgb_pixels {prim} spatial std={stds}, expected > 1")
        rows.append(f"rgb_pixels {prim}\tspatial std={min(stds):.3f}..{max(stds):.3f}")
    if not rows:
        raise ValueError("rgb_pixels samples=0")
    return rows


def check_wheels_moved(records):
    commands = [r for r in records if r["kind"] == "wheel_command"]
    targets = [(r.get("left"), r.get("right")) for r in commands]
    if not targets or targets[0] != (0, 0) or any(not all(map(finite, pair)) for pair in targets):
        raise ValueError(f"wheel_command left/right={targets}, expected initial zero and finite targets")
    prim = commands[0].get("prim")
    samples = streams(records, "joint_state").get(prim, [])
    stamps = [r.get("stamp") for r in commands if r.get("prim") == prim]
    joint_stamps = [s.get("stamp") for s in samples]
    if len(stamps) != len(commands) or stamps != joint_stamps:
        raise ValueError(f"wheel_command {prim} stamps={stamps} joint_state stamps={joint_stamps}")
    switch = next((i for i, target in enumerate(targets) if all(target)), 0)
    if switch == len(samples) - 1:
        raise ValueError(f"wheels {prim} command stamp={stamps[switch]} subsequent joint samples=0")
    rows = [f"wheel_command {prim}\tleft/right={targets[0]} -> {targets[-1]} deg/s"]
    failures = []
    if not all(targets[-1]):
        failures.append(f"{rows[0]}, expected nonzero final targets on both wheels")
    for name in WHEELS:
        positions = []
        for sample in (samples[switch], samples[-1]):
            names, values = sample.get("names", []), sample.get("positions", [])
            if name not in names or names.index(name) >= len(values):
                raise ValueError(f"{name} {prim} names={names} positions={values}")
            positions.append(values[names.index(name)])
        a, b = positions
        delta = b - a if all(map(finite, positions)) else math.nan
        row = f"{name} {prim}\tbefore={a} after={b} delta={delta} rad"
        if not abs(delta) > 0.5:
            failures.append(f"{row}, expected |delta| > 0.5 rad")
        rows.append(row)
    if failures:
        raise ValueError("\n".join(failures))
    return rows


def analyze(records, mode):
    rows = []
    for kind in KINDS:
        sources = streams(records, kind)
        if not sources:
            raise ValueError(f"{kind} streams=0")
        for prim, samples in sources.items():
            rows.append(check_stamps_increase(records, kind, prim, 4 if kind == "joint_state" else 2))
            if kind == "rgb" and any(not s.get("count", 0) > 0 for s in samples):
                raise ValueError(f"rgb {prim} counts={[s.get('count') for s in samples]}")
    if mode == "driver":
        rows.extend(check_wheels_moved(records))
        rows.extend(check_rgb_not_flat(records))
    rows.extend(check_imu_gravity(records))
    rows.extend(check_lidar(records))
    return rows


def main():
    parser = argparse.ArgumentParser(description="Check physical values from a Nova Carter acceptance log.")
    parser.add_argument("mode", choices=("readme", "driver"))
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    try:
        with args.log.open(encoding="utf-8", errors="replace") as lines:
            print("\n".join(analyze(parse_records(lines), args.mode)))
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
