import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.stream

_VERDICT = Path(__file__).resolve().parents[3] / "script/ci/visual_e2e/verdict.py"


def _verdict():
    assert _VERDICT.is_file(), "missing shared RGBA statistics and frame verdict"
    return runpy.run_path(str(_VERDICT))


def _passes(module, stats, **rtc):
    return module["frame_passes"](
        stats, **{"connected": True, "tracks": 1, "video_width": 1920, **rtc}
    )


@pytest.mark.parametrize(
    "rgba, mean, peak, bright, red, passed",
    [
        (bytes([0, 0, 0, 255]) * 100, 0, 0, 0, 0, False),
        (bytes([18, 18, 18, 255, 40, 40, 40, 255]) * 350, 29, 40, 1, 0, False),
        ((bytes([240, 0, 0, 255]) * 7 + bytes([40, 40, 40, 255]) * 693),
         (240 * 0.2126 + 99 * 40) / 100, 240 * 0.2126, 1, 0.01, True),
    ],
    ids=["opaque-black", "default-grey-grid", "one-percent-red-cube"],
)
def test_rgba_frame_verdict(rgba, mean, peak, bright, red, passed):
    module = _verdict()
    stats = module["pixel_stats"](rgba)
    for key, expected in (("meanLuma", mean), ("maxLuma", peak),
                          ("brightFraction", bright), ("redFraction", red)):
        assert stats[key] == pytest.approx(expected), key
    assert _passes(module, stats) is passed


def test_pixel_classifiers_use_strict_cutoffs():
    pixels = [
        (120, 0, 0), (121, 55, 0), (121, 0, 55), (121, 54, 54),
        (16, 16, 16), (17, 17, 17), (0, 0, 0),
    ]
    rgba = b"".join(bytes((*rgb, 255)) * 7 for rgb in pixels)
    stats = _verdict()["pixel_stats"](rgba)
    assert stats["redFraction"] == pytest.approx(1 / 7)
    assert stats["brightFraction"] == pytest.approx(5 / 7)


@pytest.mark.parametrize(
    "stats_change, rtc_change, passes",
    [
        ({"brightFraction": 0.1}, {}, True),
        ({}, {"connected": False}, False),
        ({}, {"tracks": 0}, False),
        ({}, {"video_width": 0}, False),
        ({"meanLuma": 7.99}, {}, False),
        ({"maxLuma": 31.99}, {}, False),
        ({"brightFraction": 0.0999}, {}, False),
        ({"redFraction": 0.0099}, {}, False),
    ],
    ids=["at-all-thresholds", "disconnected", "no-track", "no-video",
         "dim-mean", "dim-peak", "too-few-bright", "too-little-red"],
)
def test_each_gate_is_required(stats_change, rtc_change, passes):
    stats = dict(meanLuma=8, maxLuma=32, brightFraction=0.1, redFraction=0.01)
    assert _passes(_verdict(), {**stats, **stats_change}, **rtc_change) is passes


@pytest.mark.parametrize(
    "background, highlight, highlighted, require_red, passes",
    [
        (2, 120, 26, False, True),
        (0, 98, 10, False, True),
        (0, 0, 0, False, False),
        (0, 20, 5, False, False),
        (2, 120, 26, True, False),
        (0, 98, 10, True, False),
    ],
    ids=["idle-stage", "clean-host-hud-only", "all-black", "nearly-black",
         "idle-stage-requires-red", "clean-host-hud-only-requires-red"],
)
def test_sparse_frame_verdict(background, highlight, highlighted, require_red, passes):
    # Each group of seven pixels contributes one luma sample.
    rgba = (bytes([background] * 3 + [255]) * (7 * (1000 - highlighted))
            + bytes([highlight] * 3 + [255]) * (7 * highlighted))
    module = _verdict()
    stats = module["pixel_stats"](rgba)
    assert stats["brightFraction"] == pytest.approx(highlighted / 1000)
    assert stats["redFraction"] == 0
    assert _passes(module, stats, require_red=require_red) is passes


@pytest.mark.parametrize(
    "stats_change, passes",
    [
        ({}, True),
        ({"meanLuma": 0.19}, False),
        ({"maxLuma": 31.99}, False),
        ({"brightFraction": 0.0049}, False),
    ],
    ids=["at-all-thresholds", "dim-mean", "dim-peak", "too-few-bright"],
)
def test_idle_stage_thresholds(stats_change, passes):
    stats = dict(meanLuma=0.2, maxLuma=32, brightFraction=0.005, redFraction=0)
    assert _passes(_verdict(), {**stats, **stats_change}, require_red=False) is passes


@pytest.mark.parametrize("grey", [0, 24], ids=["all-black", "below-peak"])
def test_idle_frame_rejects_black_or_dim_pixels(grey):
    module = _verdict()
    stats = module["pixel_stats"](bytes([grey, grey, grey, 255]) * 100)
    assert stats["maxLuma"] < 32
    assert stats["brightFraction"] == (0 if grey == 0 else 1)
    assert _passes(module, stats, require_red=False) is False


def test_browser_verdict_can_require_a_non_black_frame_without_requiring_red(monkeypatch):
    def passes(rgb=(40, 40, 40), **rtc_changes):
        rtc = {"connected": True, "tracks": 1, "video_width": 320, **rtc_changes}
        # Match the Playwright probe's argv, RGBA stdin, and JSON response.
        result = subprocess.run(
            [sys.executable, _VERDICT, json.dumps(rtc)], input=bytes((*rgb, 255)) * 100,
            capture_output=True, check=True,
        )
        return json.loads(result.stdout)["pass"]

    monkeypatch.setenv("VISUAL_E2E_REQUIRE_RED", "0")
    assert passes()
    assert not passes(rgb=(0, 0, 0))
    assert not passes(connected=False)
    assert not passes(tracks=0)
    assert not passes(video_width=0)

    monkeypatch.setenv("VISUAL_E2E_REQUIRE_RED", "1")
    assert not passes()
    monkeypatch.delenv("VISUAL_E2E_REQUIRE_RED")
    assert not passes()
