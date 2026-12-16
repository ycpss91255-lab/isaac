import argparse
import json
import math
import sys
from pathlib import Path
from statistics import median


KINDS = ("joint_state", "imu", "lidar_2d", "lidar_3d", "rgb")
README_SOURCE_COUNTS = {"imu": 5, "rgb": 12}
FRONT_LIDAR = "/nova_carter/chassis_link/sensors/front_RPLidar/RPLidar_S2E"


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
            norms.append(norm)
        center = median(norms) if norms and all(map(finite, norms)) else math.nan
        if not 9.3 <= center <= 10.3:
            offending = [
                f"stamp={sample.get('stamp')} lin_acc={sample.get('lin_acc')} norm={norm}"
                for sample, norm in zip(samples, norms) if not 9.3 <= norm <= 10.3
            ]
            raise ValueError(f"imu {prim} median={center}, expected 9.3..10.3 m/s^2, samples={offending}")
        rows.append(f"imu {prim}\tgravity norm={min(norms):.5f}..{max(norms):.5f} median={center:.5f} m/s^2")
    if not rows:
        raise ValueError("imu gravity samples=0")
    return rows


def check_lidar(records):
    rows = []
    for kind in ("lidar_3d", "lidar_2d"):
        groups = streams(records, kind)
        if not groups:
            raise ValueError(f"{kind} streams=0")
        if kind == "lidar_2d" and FRONT_LIDAR not in groups:
            raise ValueError(f"{kind} {FRONT_LIDAR} samples=0")
        for prim, samples in groups.items():
            scans = []
            for sample in samples:
                count, low, high = (sample.get(key) for key in ("count", "min", "max"))
                if count == 0:
                    continue
                if not (isinstance(count, int) and count > 0 and finite(low) and finite(high) and low < high):
                    raise ValueError(f"{kind} {prim} stamp={sample.get('stamp')} count={count} min={low} max={high}")
                scans.append((count, low, high))
            if scans:
                count, low, high = scans[-1]
                rows.append(f"{kind} {prim}\tcount={count} min={low:.5f} max={high:.5f}")
            elif kind == "lidar_3d" or prim == FRONT_LIDAR:
                raise ValueError(f"{kind} {prim} count=0 samples={len(samples)}")
            else:
                rows.append(f"{kind} {prim}\tcount=0")
    return rows


def depth_unavailable(records):
    return any(record["kind"] == "depth" and record.get("status") == "無此輸出" for record in records)


def analyze(records):
    if not depth_unavailable(records):
        raise ValueError("depth missing status 無此輸出")
    rows = ["depth\t無此輸出"]
    for kind in KINDS:
        sources = streams(records, kind)
        if kind in README_SOURCE_COUNTS and len(sources) != README_SOURCE_COUNTS[kind]:
            raise ValueError(f"{kind} streams={len(sources)}, expected {README_SOURCE_COUNTS[kind]}")
        if not sources:
            raise ValueError(f"{kind} streams=0")
        for prim, samples in sources.items():
            rows.append(check_stamps_increase(records, kind, prim, 4 if kind == "joint_state" else 2))
            if kind == "rgb" and any(not s.get("count", 0) > 0 for s in samples):
                raise ValueError(f"rgb {prim} counts={[s.get('count') for s in samples]}")
    rows.extend(check_imu_gravity(records))
    rows.extend(check_lidar(records))
    return rows


WHEELS = ("joint_wheel_left", "joint_wheel_right")
WHEEL_MIN_TOTAL_RAD = 0.1
WHEEL_MIN_SPAN_SECONDS = 30.0
WHEEL_MIN_SAMPLES = 10
WHEEL_REVERSE_TOLERANCE_RAD = 1e-4
WHEEL_SETTLING_SECONDS = 5.0
WHEEL_WINDOWS = 3
WHEEL_MIN_RAD_PER_SECOND = 0.004


def check_wheels_advance(samples, name):
    settled_at = samples[0]["stamp"] + WHEEL_SETTLING_SECONDS
    end = samples[-1]["stamp"]
    samples = [sample for sample in samples if sample["stamp"] >= settled_at]
    if not samples:
        raise ValueError(f"{name} has no samples after settling")
    values = []
    for sample in samples:
        names, positions = sample.get("names", []), sample.get("positions", [])
        if name not in names or names.index(name) >= len(positions) or not finite(positions[names.index(name)]):
            raise ValueError(f"{name} names={names} positions={positions}")
        values.append(positions[names.index(name)])
    total = values[-1] - values[0]
    sign = 1 if total >= 0 else -1
    reversed_steps = [(a, b) for a, b in zip(values, values[1:]) if sign * (b - a) < -WHEEL_REVERSE_TOLERANCE_RAD]
    row = f"{name}\tfirst={values[0]:.6f} last={values[-1]:.6f} total change={total:.6f} rad over {len(values)} samples"
    if abs(total) < WHEEL_MIN_TOTAL_RAD:
        raise ValueError(f"{row}, expected |total change| >= {WHEEL_MIN_TOTAL_RAD} rad")
    if reversed_steps:
        raise ValueError(f"{row}, not monotonic: {len(reversed_steps)} steps against the motion, first {reversed_steps[0]}")
    width = (end - settled_at) / WHEEL_WINDOWS
    minimum = width * WHEEL_MIN_RAD_PER_SECOND
    start = settled_at
    for index in range(1, WHEEL_WINDOWS + 1):
        stop = end if index == WHEEL_WINDOWS else settled_at + index * width
        window = [value for sample, value in zip(samples, values) if start <= sample["stamp"] <= stop]
        advance = sign * (window[-1] - window[0]) if window else 0.0
        if advance < minimum:
            raise ValueError(f"{name} window {start:.3f}..{stop:.3f} s advanced {advance:.6f} rad "
                             f"over {len(window)} samples, expected >= {minimum:.6f} rad")
        start = stop
    return row


def analyze_wheels(records):
    sources = streams(records, "joint_state")
    if not sources:
        raise ValueError("joint_state streams=0")
    rows = []
    for prim, samples in sources.items():
        if len(samples) < WHEEL_MIN_SAMPLES:
            raise ValueError(f"joint_state {prim} samples={len(samples)}, expected {WHEEL_MIN_SAMPLES}+")
        rows.append(check_stamps_increase(records, "joint_state", prim, WHEEL_MIN_SAMPLES))
        span = samples[-1]["stamp"] - samples[0]["stamp"]
        if span < WHEEL_MIN_SPAN_SECONDS:
            raise ValueError(f"joint_state {prim} stamp span={span:.3f} s, expected >= {WHEEL_MIN_SPAN_SECONDS} s")
        failures = []
        for name in WHEELS:
            try:
                rows.append(check_wheels_advance(samples, name))
            except ValueError as error:
                failures.append(str(error))
        if failures:
            raise ValueError("; ".join(failures))
    return rows


def main():
    parser = argparse.ArgumentParser(description="Check physical values from a Nova Carter acceptance log.")
    parser.add_argument("mode", choices=("readme", "wheels"))
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    try:
        with args.log.open(encoding="utf-8", errors="replace") as lines:
            records = parse_records(lines)
            print("\n".join(analyze_wheels(records) if args.mode == "wheels" else analyze(records)))
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
