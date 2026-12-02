"""Check the Jetbot Python output runner's first RGB frame deadline (#636)."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.core

_RUNNER_DIR = Path(__file__).resolve().parents[2] / "integration" / "no_ros"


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
    monkeypatch.syspath_prepend(str(_RUNNER_DIR))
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
