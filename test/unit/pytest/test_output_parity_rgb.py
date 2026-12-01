"""Hosted tests for Jetbot RGB warm-up, anti-aliasing and parity (#590)."""

from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.core

_GPU_TEST_DIR = Path(__file__).resolve().parents[2] / "integration" / "pytest"


@pytest.mark.parametrize(
    "arrival_tick,seconds_per_tick,expected_steps,expected_first",
    [
        pytest.param(0, 0.25, 3, 0, id="early-frame"),
        pytest.param(2, 0.25, 3, 2, id="last-minimum-tick"),
        pytest.param(4, 0.125, 5, 4, id="after-minimum"),
        pytest.param(7, 0.125, 8, 7, id="frame-at-deadline"),
        pytest.param(None, 0.125, 8, -1, id="timeout"),
        pytest.param(None, 0.5, 3, -1, id="minimum-outlasts-budget"),
        pytest.param(2, 0.5, 3, -1, id="late-frame-during-minimum"),
    ],
)
def test_rgb_warmup(monkeypatch, arrival_tick, seconds_per_tick, expected_steps, expected_first):
    monkeypatch.syspath_prepend(str(_GPU_TEST_DIR.with_name("no_ros")))
    from _output_mode_runner import _warm_up_rgb

    steps = 0
    now = 100.0

    def step():
        nonlocal steps, now
        assert steps < expected_steps
        steps += 1
        now += seconds_per_tick

    def has_rgb():
        return arrival_tick is not None and steps > arrival_tick

    result = _warm_up_rgb(step, has_rgb, 3, 1.0, clock=lambda: now)
    assert result == (expected_steps, expected_first)
    assert steps == expected_steps


@pytest.mark.parametrize("rgb_ready,expected_marker", [
    (False, "[PARITY PREROLL] ticks=3 seconds=1.500 rgb=0"),
    (True, "[PARITY PREROLL] ticks=2 seconds=1.000 rgb=1"),
])
def test_parity_preroll_only_reads_rgb(monkeypatch, capsys, rgb_ready, expected_marker):
    monkeypatch.syspath_prepend(str(_GPU_TEST_DIR))
    monkeypatch.syspath_prepend(str(_GPU_TEST_DIR.parents[2] / "framework"))
    monkeypatch.setenv("PARITY_RGB_WAIT_SEC", "1.5")
    from _output_parity_runner import _preroll_rgb

    ticks = 0

    def update():
        nonlocal ticks
        ticks += 1
        assert ticks <= 3

    def read_rgb():
        if rgb_ready and ticks == 2:
            return [[[1, 2, 3]]]
        return None

    def read_physics():
        pytest.fail("pre-roll consumed a physics reading before tick 0")

    sources = [("joints", "joint_state", read_physics), ("imu", "imu", read_physics),
               ("camera", "rgb", read_rgb)]
    _preroll_rgb(SimpleNamespace(update=update), sources, clock=lambda: ticks * 0.5)
    assert capsys.readouterr().out.strip() == expected_marker


@pytest.mark.parametrize(
    "mode,launch_args,runtime_settings",
    [
        ("none", [], {}),
        ("args", ["--/rtx/post/aa/op=0"], {}),
        ("runtime", [], {"/rtx/post/aa/op": 0, "/rtx/post/dlss/execMode": 0}),
        ("both", ["--/rtx/post/aa/op=0"],
         {"/rtx/post/aa/op": 0, "/rtx/post/dlss/execMode": 0}),
    ],
)
def test_parity_aa_options(monkeypatch, mode, launch_args, runtime_settings):
    monkeypatch.syspath_prepend(str(_GPU_TEST_DIR))
    from _output_parity_runner import _aa_options

    assert _aa_options(mode) == (launch_args, runtime_settings)


def test_invalid_parity_aa_mode(monkeypatch):
    monkeypatch.syspath_prepend(str(_GPU_TEST_DIR))
    from _output_parity_runner import _aa_options

    with pytest.raises(ValueError, match="typo"):
        _aa_options("typo")


@pytest.mark.parametrize(
    "noise_equal,candidate_equal,noise_mean,noise_frac,cand_mean,cand_frac,expected",
    [
        pytest.param(1, 1, 0, 0, 0, 0, True, id="both-exact"),
        pytest.param(1, 0, 0, 0, 0.001, 0.001, False, id="exact-noise-requires-exact"),
        pytest.param(0, 0, 0.046875, 0.04, 0.140625, 0.12, True, id="at-three-times-noise"),
        pytest.param(0, 0, 0.046875, 0.04, 0.141, 0.12, False, id="mean-over-limit"),
        pytest.param(0, 0, 0.046875, 0.04, 0.140625, 0.121, False, id="frac-over-limit"),
        pytest.param(0, 0, 0.03, 0.02, 0.10, 0.10, True, id="at-minimum-limits"),
        pytest.param(0, 0, 0.03, 0.02, 0.30, 0.03, False, id="old-mean-limit-too-loose"),
        pytest.param(0, 0, 0.046875, 0.02, 0.14, 0.13, False, id="old-frac-limit-too-loose"),
    ],
)
def test_rgb_within_noise_floor(
    monkeypatch, noise_equal, candidate_equal, noise_mean, noise_frac, cand_mean,
    cand_frac, expected,
):
    monkeypatch.syspath_prepend(str(_GPU_TEST_DIR))
    from test_output_parity_gpu import rgb_within_noise_floor

    assert rgb_within_noise_floor(
        noise_equal, candidate_equal, noise_mean, noise_frac, cand_mean, cand_frac,
    ) is expected
