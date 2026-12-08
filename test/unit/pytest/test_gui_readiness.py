"""Exercise Kit readiness with recorded menu and window observations."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.gui


@pytest.fixture
def desktop(monkeypatch):
    monkeypatch.syspath_prepend(Path(__file__).resolve().parents[2] / "gui")
    from gui_probe import wait_for_gui

    class Desktop:
        frames = 0
        rebuilds = 0

        def advance(self):
            self.frames += 1

        def rebuild(self):
            self.rebuilds += 1

        def poll(self, states, timeout):
            def sample():
                return states[min(self.frames, len(states) - 1)]

            return wait_for_gui(
                sample, self.advance, self.rebuild, timeout=timeout,
                clock=lambda: self.frames,
            )

    return Desktop()


def test_waits_for_menu_and_both_windows(desktop):
    states = [(False, True, True), (True, False, True), (True, True, False),
              (True, True, True)]
    assert desktop.poll(states, timeout=10) == 3
    assert desktop.rebuilds >= 1


@pytest.mark.parametrize("state", [(False, True, True), (True, False, True),
                                   (True, True, False)])
def test_incomplete_desktop_times_out_before_menu_action(desktop, state):
    with pytest.raises(TimeoutError, match="就緒逾時"):
        desktop.poll([state], timeout=4)
    assert desktop.frames == 4
