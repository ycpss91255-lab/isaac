import argparse
import json
import math
import sys
from pathlib import Path
from statistics import median


KINDS = ("joint_state", "imu", "lidar_2d", "lidar_3d", "rgb")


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


def analyze(records):
    rows = []
    for kind in KINDS:
        sources = streams(records, kind)
        if not sources:
            raise ValueError(f"{kind} streams=0")
        for prim, samples in sources.items():
            rows.append(check_stamps_increase(records, kind, prim, 4 if kind == "joint_state" else 2))
            if kind == "rgb" and any(not s.get("count", 0) > 0 for s in samples):
                raise ValueError(f"rgb {prim} counts={[s.get('count') for s in samples]}")
    rows.extend(check_imu_gravity(records))
    rows.extend(check_lidar(records))
    return rows


def main():
    parser = argparse.ArgumentParser(description="Check physical values from a Nova Carter acceptance log.")
    parser.add_argument("mode", choices=("readme",))
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    try:
        with args.log.open(encoding="utf-8", errors="replace") as lines:
            print("\n".join(analyze(parse_records(lines))))
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
