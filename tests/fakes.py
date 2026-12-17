"""Shared test helpers and fakes."""
from __future__ import annotations

import threading
import time
from typing import Callable

from PIL import Image, ImageDraw

from gameplayer.capture import CaptureError
from gameplayer.models import Frame, Rect


def make_frame_image(width: int = 640, height: int = 360) -> Image.Image:
    """A recognisable fake game frame (not uniform, so JPEG/resize are visible)."""
    img = Image.new("RGB", (width, height), (24, 32, 48))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, height * 2 // 3, width, height], fill=(40, 110, 50))
    draw.rectangle([width // 2 - 12, height // 2 - 12, width // 2 + 12, height // 2 + 12], fill=(230, 230, 230))
    draw.text((12, 12), "FAKE GAME", fill=(255, 255, 255))
    return img


class FakeCapture:
    """In-memory CaptureBackend; can be told to fail."""

    kind = "fake"

    def __init__(self, image: Image.Image | None = None) -> None:
        self.image = image if image is not None else make_frame_image()
        self.rect = Rect(10, 20, self.image.width, self.image.height)
        self.always_fail = False
        self.grab_calls = 0
        self.closed = False
        self._lock = threading.Lock()

    def grab(self) -> Frame:
        with self._lock:
            self.grab_calls += 1
            if self.always_fail:
                raise CaptureError("fake capture failure")
            return Frame(image=self.image.copy(), timestamp=time.time(), client_rect=self.rect, source="fake")

    def close(self) -> None:
        self.closed = True


class FakeForeground:
    """ForegroundController fake tracking focus/existence and restore calls."""

    def __init__(self) -> None:
        self.focused = True
        self.exists_ = True
        self.restore_ok = True
        self.restore_calls: list[int] = []
        self._lock = threading.Lock()

    def check(self, hwnd: int) -> bool:
        return self.exists_ and self.focused

    def restore(self, hwnd: int) -> bool:
        with self._lock:
            self.restore_calls.append(hwnd)
            if self.restore_ok and self.exists_:
                self.focused = True
                return True
            return False

    def exists(self, hwnd: int) -> bool:
        return self.exists_


class FakeHotkey:
    def __init__(self) -> None:
        self.active_history: list[bool] = []

    def set_active(self, active: bool) -> None:
        self.active_history.append(bool(active))

    def is_active(self) -> bool:
        return bool(self.active_history and self.active_history[-1])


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
