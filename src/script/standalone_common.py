from __future__ import annotations

import time
from typing import Any, Callable, Dict, Optional


def kit_config(livestream_env: Optional[str]) -> Dict[str, Any]:
    from isaac_devkit.driver import parse_livestream_env

    if livestream_env not in (None, "", "0", "2"):
        raise ValueError(
            f"unsupported ISAAC_LIVESTREAM value {livestream_env!r}; "
            "expected '', '0' or '2'"
        )
    return parse_livestream_env(livestream_env)


class PeriodicTimer:
    def __init__(
        self, period_s: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        if period_s <= 0:
            raise ValueError("period_s must be > 0")
        self._period = period_s
        self._clock = clock
        self._next = clock() + period_s

    def due(self) -> bool:
        now = self._clock()
        if now < self._next:
            return False
        self._next += self._period
        if self._next <= now:
            self._next = now + self._period
        return True
