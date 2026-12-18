"""Tests for the always-on-top click guard input wrapper."""
from __future__ import annotations

from gameplayer.input_backend import DryRunInputBackend
from gameplayer.input_guard import GuardedCapture, GuardedInputBackend, TopmostClickGuard
from gameplayer.models import Frame, Rect


class FakeGuard:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def suspend(self) -> None:
        self.calls.append("suspend")

    def restore(self) -> None:
        self.calls.append("restore")


def test_mouse_press_lowers_app_and_release_restores():
    guard = FakeGuard()
    inner = DryRunInputBackend()
    backend = GuardedInputBackend(inner, guard)

    backend.press("mouse_left")
    assert guard.calls == ["suspend", "restore"]
    assert "mouse_left" in inner.pressed()

    # pressing the same token again is idempotent in the inner backend
    backend.press("mouse_left")
    assert guard.calls == ["suspend", "restore", "suspend", "restore"]

    backend.release("mouse_left")
    assert guard.calls == [
        "suspend", "restore", "suspend", "restore", "suspend", "restore",
    ]
    assert "mouse_left" not in inner.pressed()


def test_keyboard_does_not_lower_app():
    guard = FakeGuard()
    inner = DryRunInputBackend()
    backend = GuardedInputBackend(inner, guard)
    backend.press("a")
    backend.release("a")
    assert guard.calls == []


def test_mouse_wheel_is_guarded():
    guard = FakeGuard()
    inner = DryRunInputBackend()
    backend = GuardedInputBackend(inner, guard)
    backend.wheel(120)
    assert guard.calls == ["suspend", "restore"]
    assert any(ev[1] == "wheel" for ev in inner.timeline)


def test_release_all_guards_mouse_buttons_only():
    guard = FakeGuard()
    inner = DryRunInputBackend()
    backend = GuardedInputBackend(inner, guard)
    backend.press("a")
    backend.press("mouse_left")
    guard.calls.clear()
    backend.release_all()
    assert guard.calls == ["suspend", "restore"]
    assert inner.pressed() == set()

    guard.calls.clear()
    backend.press("a")
    guard.calls.clear()
    backend.release_all()
    assert guard.calls == []
    assert inner.pressed() == set()


def test_failed_press_restores_app():
    guard = FakeGuard()

    class FailingInner(DryRunInputBackend):
        def _send_press(self, token):
            raise OSError("boom")

    inner = FailingInner()
    backend = GuardedInputBackend(inner, guard)
    try:
        backend.press("mouse_left")
    except OSError:
        pass
    assert guard.calls == ["suspend", "restore"]


def test_topmost_click_guard_nests_suspensions(monkeypatch):
    import gameplayer.input_guard as guardmod

    calls: list[str] = []
    monkeypatch.setattr(guardmod, "set_window_below", lambda hwnd: calls.append(f"below:{hwnd}") or True)
    monkeypatch.setattr(guardmod, "set_window_topmost", lambda hwnd: calls.append(f"top:{hwnd}") or True)
    guard = TopmostClickGuard(4242, settle_s=0.0)
    guard.suspend()
    guard.suspend()
    assert guard.suspended() is True
    assert calls == ["below:4242"]
    guard.restore()
    assert guard.suspended() is True
    assert calls == ["below:4242"]
    guard.restore()
    assert guard.suspended() is False
    assert calls == ["below:4242", "top:4242"]
    guard.restore()  # extra restore is a no-op
    assert calls == ["below:4242", "top:4242"]

    guard.suspend()
    guard.force_restore()
    assert guard.suspended() is False
    assert calls == ["below:4242", "top:4242", "below:4242", "top:4242"]


def test_guarded_capture_lowers_app_around_grab(monkeypatch):
    import gameplayer.input_guard as guardmod

    calls: list[str] = []
    monkeypatch.setattr(guardmod, "set_window_below", lambda hwnd: calls.append("below") or True)
    monkeypatch.setattr(guardmod, "set_window_topmost", lambda hwnd: calls.append("top") or True)
    guard = TopmostClickGuard(77, settle_s=0.0)

    class Inner:
        kind = "mss"

        def grab(self):
            calls.append("grab")
            return Frame(image=None, timestamp=0.0, client_rect=Rect(0, 0, 2, 2), source="mss")

        def close(self):
            calls.append("close")

    cap = GuardedCapture(Inner(), guard)
    assert cap.kind == "mss"
    frame = cap.grab()
    assert frame.source == "mss"
    assert calls == ["below", "grab", "top"]
    cap.close()
    assert calls[-1] == "close"

    class Failing:
        kind = "mss"

        def grab(self):
            raise RuntimeError("capture failed")

        def close(self):
            pass

    cap2 = GuardedCapture(Failing(), guard)
    try:
        cap2.grab()
    except RuntimeError:
        pass
    assert guard.suspended() is False
