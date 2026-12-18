"""Keep an always-on-top control window from swallowing the AI's mouse clicks.

The app stays visible on top while a job runs. Right before a mouse button is
pressed, the topmost app window is dropped to the bottom of the z-order without
activating anything; the click then reaches the game underneath. Once every
mouse button is released the app returns to the topmost band without stealing
focus, so the user keeps seeing the run status and the game keeps focus.
"""
from __future__ import annotations

import threading
import time

from .input_backend import MOUSE_TOKENS, normalize_token
from .winapi import set_window_below, set_window_topmost


class TopmostClickGuard:
    """Temporarily lowers one window below the game, then restores topmost.

    Suspensions can nest (a mouse button down overlapping an mss capture grab,
    for example): the window is lowered on the first ``suspend`` and raised
    again when the matching last ``restore`` runs.
    """

    def __init__(self, app_hwnd: int, settle_s: float = 0.025) -> None:
        self.app_hwnd = int(app_hwnd)
        self._settle_s = max(0.0, float(settle_s))
        self._lock = threading.RLock()
        self._depth = 0

    def suspend(self) -> None:
        with self._lock:
            self._depth += 1
            first = self._depth == 1
        if not first:
            return
        set_window_below(self.app_hwnd)
        if self._settle_s > 0:
            # Let the compositor/hit-testing catch up before the button down.
            time.sleep(self._settle_s)

    def restore(self) -> None:
        with self._lock:
            if self._depth <= 0:
                return
            self._depth -= 1
            last = self._depth == 0
        if last:
            set_window_topmost(self.app_hwnd)

    def force_restore(self) -> None:
        with self._lock:
            self._depth = 0
        set_window_topmost(self.app_hwnd)

    def suspended(self) -> bool:
        with self._lock:
            return self._depth > 0


class GuardedCapture:
    """Briefly lowers the topmost app around each grab of the wrapped capture.

    Used for the mss fallback, which copies the visible desktop: without this
    the always-on-top app window would be baked into the frame the model and
    the preview see.
    """

    def __init__(self, inner, guard: TopmostClickGuard) -> None:
        self._inner = inner
        self._guard = guard
        self.kind = getattr(inner, "kind", "base")

    def grab(self):
        self._guard.suspend()
        try:
            return self._inner.grab()
        finally:
            self._guard.restore()

    def close(self) -> None:
        self._inner.close()

    def __getattr__(self, name):
        return getattr(self._inner, name)


class GuardedInputBackend:
    """Delegates to an input backend, lowering the app for each mouse event.

    The app is lowered only for the instant a mouse button down/up, wheel or
    scroll is injected, then immediately restored on top without activating.
    Held buttons therefore do not hide the app for a whole attack intent while
    both down and up still land on the game window underneath.
    """

    def __init__(self, inner, guard: TopmostClickGuard, post_delay_s: float = 0.02) -> None:
        self._inner = inner
        self._guard = guard
        self._post_delay_s = max(0.0, float(post_delay_s))

    def _guarded(self, fn):
        self._guard.suspend()
        try:
            return fn()
        finally:
            if self._post_delay_s > 0:
                # Give the input event time to be routed while the game is on top.
                time.sleep(self._post_delay_s)
            self._guard.restore()

    def press(self, token: str) -> None:
        t = normalize_token(token)
        if t in MOUSE_TOKENS:
            self._guarded(lambda: self._inner.press(t))
        else:
            self._inner.press(t)

    def release(self, token: str) -> None:
        t = normalize_token(token)
        if t in MOUSE_TOKENS:
            self._guarded(lambda: self._inner.release(t))
        else:
            self._inner.release(t)

    def release_all(self) -> None:
        try:
            held = set(self._inner.pressed())
        except Exception:
            held = set()
        if any(tok in MOUSE_TOKENS for tok in held):
            self._guarded(self._inner.release_all)
        else:
            self._inner.release_all()

    def pressed(self) -> set[str]:
        return self._inner.pressed()

    def move_rel(self, dx: float, dy: float) -> None:
        self._inner.move_rel(dx, dy)

    def move_abs(self, x: int, y: int) -> None:
        self._inner.move_abs(x, y)

    def wheel(self, amount: int) -> None:
        self._guarded(lambda: self._inner.wheel(amount))

    def type_text(self, text: str) -> None:
        self._inner.type_text(text)

    def __getattr__(self, name):
        return getattr(self._inner, name)
