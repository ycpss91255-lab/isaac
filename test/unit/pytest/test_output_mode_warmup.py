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
        return 100.0  # The renderer was ready when warm-up began.

    def first_rgb_at():
        if arrival_tick is not None and steps > arrival_tick:
            return 100.0 + (arrival_tick + 1) * seconds_per_tick
        return None

    result = _warm_up_rgb(step, first_rgb_at, 3, 1.0, clock=lambda: now)
    assert result == (expected_steps, expected_first)
    assert steps == expected_steps


@pytest.mark.parametrize(
    "arrival_tick,expected",
    [(3, (4, 3)), (None, (5, -1))],
    ids=["callback-after-cold-render", "render-without-callback"],
)
def test_cold_renderer(monkeypatch, arrival_tick, expected):
    monkeypatch.syspath_prepend(str(_RUNNER_DIR))
    from _output_mode_runner import _warm_up_rgb

    # The third Kit update blocks in shader compilation. The renderer then
    # produces a color buffer, and later updates consume the callback budget.
    times = iter([0.25, 0.5, 12.0, 12.5, 13.0])
    now = 0.0
    tick = -1

    def step():
        nonlocal now, tick
        now = next(times)
        tick += 1
        return 12.0 if tick >= 2 else None

    def first_rgb_at():
        return 12.5 if arrival_tick is not None and tick >= arrival_tick else None

    assert _warm_up_rgb(step, first_rgb_at, 3, 1.0, clock=lambda: now) == expected


@pytest.mark.parametrize(
    "renders,arrival_times,expected_tick",
    [
        ([None, 2.0], [0.5, 0.5], 0),
        ([1.0, 1.0], [None, 2.0], 1),
    ],
    ids=["callback-before-drawable-event", "callback-before-update-returns"],
)
def test_records_actual_callback(monkeypatch, renders, arrival_times, expected_tick):
    monkeypatch.syspath_prepend(str(_RUNNER_DIR))
    from _output_mode_runner import _warm_up_rgb

    tick = -1

    def step():
        nonlocal tick
        tick += 1
        return renders[tick]

    def clock():
        return 0.0 if tick < 0 else (1.5, 3.0)[tick]

    assert _warm_up_rgb(
        step, lambda: arrival_times[tick], 2, 1.0, clock=clock
    ) == (2, expected_tick)
