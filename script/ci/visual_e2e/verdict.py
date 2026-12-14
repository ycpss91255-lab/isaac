import json
import os
import sys


def pixel_stats(rgba):
    if not rgba or len(rgba) % 4:
        raise ValueError("expected whole RGBA pixels")
    red = bright = sampled = 0
    total_luma = peak = 0.0
    for offset in range(0, len(rgba), 4):
        r, g, b = rgba[offset:offset + 3]
        if r > 120 and r > 2.2 * g and r > 2.2 * b:
            red += 1
        if offset % 28 == 0:
            luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
            sampled += 1
            total_luma += luma
            peak = max(peak, luma)
            bright += luma > 16
    return dict(meanLuma=total_luma / sampled, maxLuma=peak,
                brightFraction=bright / sampled, redFraction=red / (len(rgba) // 4))


def frame_passes(stats, *, connected, tracks, video_width, require_red=True):
    # The idle Isaac stage has dark grid lines and axes on black (meanLuma ~1.5),
    # so the non-red probe accepts a lower mean and fewer bright pixels.
    min_mean_luma = 8 if require_red else 1
    min_bright_fraction = 0.1 if require_red else 0.01
    return (connected and tracks > 0 and video_width > 0
            and stats["meanLuma"] >= min_mean_luma and stats["maxLuma"] >= 32
            and stats["brightFraction"] >= min_bright_fraction
            and (not require_red or stats["redFraction"] >= 0.01))


if __name__ == "__main__":
    rtc = json.loads(sys.argv[1])
    stats = pixel_stats(sys.stdin.buffer.read())
    require_red = os.environ.get("VISUAL_E2E_REQUIRE_RED") != "0"
    print(json.dumps({"stats": stats, "pass": frame_passes(stats, **rtc, require_red=require_red)}))
