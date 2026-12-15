import json
import runpy
import sys
from pathlib import Path

MIN_MEAN_LUMA = 8
MIN_MAX_LUMA = 32
MIN_BRIGHT_FRACTION = 0.1
MIN_PEAK_ABOVE_MEAN = 8


def main():
    pixel_stats = runpy.run_path(str(Path(__file__).resolve().parent / "visual_e2e/verdict.py"))["pixel_stats"]
    try:
        stats = pixel_stats(sys.stdin.buffer.read())
    except ValueError as error:
        print(f"GUI window screenshot is unusable: {error}", file=sys.stderr)
        return 1
    print(json.dumps(stats))
    if (stats["meanLuma"] < MIN_MEAN_LUMA or stats["maxLuma"] < MIN_MAX_LUMA
            or stats["brightFraction"] < MIN_BRIGHT_FRACTION):
        print(f"GUI window is black or too dim: meanLuma {stats['meanLuma']:.2f} < {MIN_MEAN_LUMA}, "
              f"maxLuma {stats['maxLuma']:.2f} < {MIN_MAX_LUMA} or brightFraction "
              f"{stats['brightFraction']:.3f} < {MIN_BRIGHT_FRACTION}", file=sys.stderr)
        return 1
    spread = stats["maxLuma"] - stats["meanLuma"]
    if spread < MIN_PEAK_ABOVE_MEAN:
        print(f"GUI window has too little luminance spread: maxLuma - meanLuma = {spread:.2f} "
              f"< {MIN_PEAK_ABOVE_MEAN}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
