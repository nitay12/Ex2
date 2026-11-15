"""Injectable clock.

All time-dependent logic (code windows, grace period, attendance window,
per-minute reactions, comment closing, homework deadlines) reads time from a
Clock so tests can move time forward deterministically.
"""
from __future__ import annotations

import time


class Clock:
    """Real wall clock (Unix seconds as float)."""

    def now(self) -> float:
        return time.time()


class FakeClock(Clock):
    """Clock for tests; starts at a fixed instant and only moves when told."""

    def __init__(self, start: float = 1_800_000_000.0):
        self._now = float(start)

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds

    def set(self, value: float) -> None:
        self._now = float(value)
