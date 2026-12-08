"""Exercise the delivery and timeout conditions used by the GPU fixture."""

import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integration" / "pytest"))
import _output_hub_runner as runner  # noqa: E402

pytestmark = pytest.mark.core


def test_warmup_finishes_when_the_last_source_delivers():
    counts = Counter()
    app = Mock()

    def poll(_stamp):
        counts["rgb"] += 1
        if app.update.call_count == 3:
            counts["lidar_3d"] += 1

    out = SimpleNamespace(step=poll)
    runner._wait_for_sources(app, out, counts, ("rgb", "lidar_3d"), deadline=float("inf"))
    assert app.update.call_count == 3


def test_slow_renders_stop_at_the_deadline_with_missing_sources(monkeypatch):
    app = Mock()
    # Each rendered frame takes two seconds. The lidar never delivers.
    clock = SimpleNamespace(monotonic=lambda: 2.0 * app.update.call_count)
    monkeypatch.setattr(runner, "time", clock)
    counts = Counter(rgb=1)
    with pytest.raises(TimeoutError, match=r"2 renders.*lidar_3d"):
        runner._wait_for_sources(app, Mock(), counts, ("rgb", "lidar_3d"), deadline=4)
    assert app.update.call_count == 2


def test_cold_sources_can_deliver_after_900_renders_within_the_budget(monkeypatch):
    app = Mock()
    clock = SimpleNamespace(monotonic=lambda: app.update.call_count / 10)
    monkeypatch.setattr(runner, "time", clock)
    counts = Counter()

    def poll(stamp):
        if stamp >= 95:
            counts["lidar_3d"] += 1

    out = SimpleNamespace(step=poll)
    renders = runner._wait_for_sources(app, out, counts, ("lidar_3d",), deadline=100)
    assert renders == 950
