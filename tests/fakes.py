"""Shared test helpers and fakes."""
from __future__ import annotations

import threading
import time
from typing import Callable


def wait_until(pred: Callable[[], bool], timeout: float = 3.0, interval: float = 0.01) -> bool:
    """Poll ``pred`` until it is truthy or ``timeout`` seconds elapse."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())


class FakeClock:
    """Manually advanced monotonic clock (kept for tests that need determinism)."""

    def __init__(self, start: float = 100.0) -> None:
        self._now = start
        self._lock = threading.Lock()

    def __call__(self) -> float:
        with self._lock:
            return self._now

    def advance(self, seconds: float) -> None:
        with self._lock:
            self._now += seconds
