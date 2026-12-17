"""Capture backend tests using a real Tk window."""
from __future__ import annotations

import sys
import time
import tkinter as tk

import pytest

from gameplayer.capture import CaptureError, MssCapture, WGCCapture, make_capture

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


@pytest.fixture(scope="module")
def _tk_root():
    # Tk on this machine cannot create a second interpreter after destroy(),
    # so all capture tests share one module-scoped root window.
    root = tk.Tk()
    root.title("AIGP capture test")
    root.geometry("320x240+120+120")
    root.resizable(False, False)
    root.update_idletasks()
    root.update()
    try:
        yield root
    finally:
        try:
            root.destroy()
        except Exception:
            pass


@pytest.fixture
def tk_window(_tk_root):
    root = _tk_root
    root.geometry("320x240+120+120")
    root.configure(bg="#203040")
    root.update_idletasks()
    root.update()
    hwnd = int(root.wm_frame(), 16)
    # let the compositor present the window
    _pump(root, 0.5)
    return root, hwnd


def _pump(root: tk.Tk, seconds: float = 0.5) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            root.update()
        except tk.TclError:
            return
        time.sleep(0.02)


def test_mss_grab_returns_client_frame(tk_window):
    root, hwnd = tk_window
    cap = MssCapture(hwnd)
    try:
        frame = cap.grab()
    finally:
        cap.close()
    assert frame.source == "mss"
    assert abs(frame.image.width - 320) <= 2
    assert abs(frame.image.height - 240) <= 2
    assert frame.client_rect.width == 320 and frame.client_rect.height == 240
    # centre pixel roughly the dark blue background (#203040 = 32,48,64)
    r, g, b = frame.image.convert("RGB").getpixel((160, 120))
    assert b > r and 10 < g < 120


def test_mss_grab_bad_hwnd_raises_capture_error():
    cap = MssCapture(0)
    with pytest.raises(CaptureError):
        cap.grab()


def test_make_capture_bad_hwnd_returns_error():
    with pytest.raises(CaptureError):
        make_capture(0, prefer_wgc=False)


def test_wgc_grab_live_smoke(tk_window):
    root, hwnd = tk_window
    try:
        cap = WGCCapture(hwnd)
    except CaptureError as exc:
        pytest.skip(f"WGC not supported in this environment: {exc}")
    try:
        _pump(root, 0.2)
        frame = cap.grab()
        assert frame.source == "wgc"
        assert 300 <= frame.image.width <= 340
        assert 220 <= frame.image.height <= 280
        # Grab a second time after content changes.
        root.configure(bg="#402010")
        _pump(root, 0.4)
        frame2 = cap.grab()
        assert frame2.image.width == frame.image.width
    finally:
        cap.close()


def test_make_capture_prefers_wgc_or_falls_back(tk_window):
    root, hwnd = tk_window
    cap = make_capture(hwnd, prefer_wgc=True)
    try:
        assert cap.kind in ("wgc", "mss")
        _pump(root, 0.1)
        frame = cap.grab()
        assert frame.image.width > 0 and frame.image.height > 0
    finally:
        cap.close()
