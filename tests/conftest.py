"""Shared fixtures: a single Tk root for tests that need a real desktop window.

Creating a second Tk interpreter after destroying the first one is unreliable
on this platform (Tcl fails to locate its library files or native code crashes
later in the process), so all window-based tests share one session-scoped root.
"""
from __future__ import annotations

import sys
import tkinter as tk

import pytest

if sys.platform == "win32":
    # The app sets DPI awareness before creating its GUI; tests that compare a
    # Tk window rectangle with captured pixels need the same physical-pixel
    # coordinate space.
    from gameplayer.winapi import enable_dpi_awareness

    enable_dpi_awareness()


@pytest.fixture(scope="session")
def tk_root():
    if sys.platform != "win32":
        pytest.skip("Tk window tests require Windows")
    try:
        root = tk.Tk()
    except tk.TclError as exc:  # e.g. no interactive desktop
        pytest.skip(f"Tk unavailable in this session: {exc}")
    root.title("AIGP test window")
    root.geometry("320x240+120+120")
    root.resizable(False, False)
    root.configure(bg="#203040")
    root.update_idletasks()
    root.update()
    try:
        yield root
    finally:
        try:
            root.destroy()
        except Exception:
            pass
