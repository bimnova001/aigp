"""Live smoke tests on a real Windows desktop: SendInput typing + WGC/mss capture.

Skipped automatically when there is no interactive desktop/session.
"""
from __future__ import annotations

import sys
import time
import tkinter as tk

import pytest

from gameplayer.capture import CaptureError, MssCapture, WGCCapture
from gameplayer.imaging import process_frame
from gameplayer.input_backend import SendInputBackend
from gameplayer.winapi import get_foreground_hwnd, set_foreground_hwnd

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop only")


def _pump(root: tk.Tk, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            root.update()
        except tk.TclError:
            return
        time.sleep(0.02)


def _clear(root: tk.Tk) -> None:
    for child in list(root.winfo_children()):
        try:
            child.destroy()
        except tk.TclError:
            pass


def _prepare_root(root: tk.Tk, title: str, geometry: str) -> None:
    root.title(title)
    root.geometry(geometry)
    root.resizable(False, False)
    root.configure(bg="#203040")
    root.update_idletasks()
    root.update()


def test_real_type_text_reaches_focused_tk_entry(tk_root):
    root = tk_root
    _prepare_root(root, "AIGP live smoke", "320x240+140+140")
    _clear(root)
    root.geometry("360x120+150+150")
    var = tk.StringVar()
    entry = tk.Entry(root, textvariable=var, font=("Segoe UI", 14))
    entry.pack(padx=12, pady=28, fill="x")
    root.update_idletasks()
    root.update()
    hwnd = int(root.wm_frame(), 16)
    root.lift()
    entry.focus_force()
    set_foreground_hwnd(hwnd, timeout_s=1.0)
    _pump(root, 0.25)

    focused = False
    try:
        focused = root.focus_get() is entry or get_foreground_hwnd() == hwnd
    except Exception:
        focused = get_foreground_hwnd() == hwnd
    if not focused:
        pytest.skip("no interactive desktop focus available")

    backend = SendInputBackend()
    backend.type_text("hi")
    deadline = time.monotonic() + 2.5
    while time.monotonic() < deadline and var.get() != "hi":
        _pump(root, 0.05)
    _clear(root)
    root.geometry("320x240+140+140")
    root.update()
    assert var.get() == "hi"


def test_wgc_and_mss_capture_real_window(tk_root):
    root = tk_root
    _clear(root)
    _prepare_root(root, "AIGP live smoke", "320x240+140+140")
    hwnd = int(root.wm_frame(), 16)
    _pump(root, 0.5)

    mss_cap = MssCapture(hwnd)
    try:
        frame = mss_cap.grab()
    finally:
        mss_cap.close()
    assert frame.source == "mss"
    assert abs(frame.image.width - 320) <= 2
    assert abs(frame.image.height - 240) <= 2
    processed = process_frame(frame.image, width=1024, quality=80, grid=True)
    assert processed.jpeg[:2] == b"\xff\xd8"
    assert processed.image.width == frame.image.width  # only downscales

    try:
        wgc_cap = WGCCapture(hwnd)
    except CaptureError as exc:
        pytest.skip(f"WGC not supported in this environment (mss passed): {exc}")
    try:
        _pump(root, 0.2)
        wframe = wgc_cap.grab()
    finally:
        wgc_cap.close()
    assert wframe.source == "wgc"
    assert 280 <= wframe.image.width <= 380
    assert 200 <= wframe.image.height <= 320
    wprocessed = process_frame(wframe.image, width=1024, quality=80, grid=True)
    assert wprocessed.jpeg[:2] == b"\xff\xd8"
    assert wprocessed.image.width <= 1024
