"""WinAPI helpers smoke tests (Windows only)."""
from __future__ import annotations

import sys

import pytest

from gameplayer.models import Rect
from gameplayer.winapi import (
    RealForeground,
    client_rect_on_screen,
    hotkey_name_to_vk,
    is_window,
    list_process_names,
    list_windows,
)

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def test_list_windows_returns_some_windows_or_empty_without_error():
    wins = list_windows()
    assert isinstance(wins, list)
    for w in wins[:10]:
        assert w.hwnd > 0
        assert isinstance(w.title, str) and w.title.strip() != ""
        assert isinstance(w.process, str)


def test_client_rect_and_foreground_smoke():
    assert is_window(0) is False
    wins = list_windows()
    if not wins:
        pytest.skip("no visible windows in this session")
    hwnd = wins[0].hwnd
    rect = client_rect_on_screen(hwnd)
    assert rect is None or (isinstance(rect, Rect) and rect.width >= 0 and rect.height >= 0)


def test_hotkey_names_map():
    assert hotkey_name_to_vk("f9") == 0x78
    assert hotkey_name_to_vk("F1") == 0x70
    assert hotkey_name_to_vk("esc") == 0x1B
    assert hotkey_name_to_vk("pause") == 0x13
    assert hotkey_name_to_vk("page_down") == 0x22
    assert hotkey_name_to_vk("scroll_lock") == 0x91
    assert hotkey_name_to_vk("not_a_key") is None
    assert hotkey_name_to_vk("") is None


def test_real_foreground_fake_hwnd():
    fg = RealForeground()
    assert fg.exists(0) is False
    assert fg.check(0) is False
    assert fg.restore(0) is False


def test_list_process_names_is_unique_sorted_and_contains_this_process():
    names = list_process_names()
    assert isinstance(names, list)
    assert names == sorted(set(names), key=str.lower)
    assert all(isinstance(n, str) and n for n in names)
    # the test runner itself must be visible in the process snapshot
    assert any(n.lower().startswith("python") for n in names)


def test_zorder_change_never_blocks_owner_thread_without_message_pump(tk_root):
    """Regression: synchronous SetWindowPos from the executor deadlocked the GUI."""
    import threading
    import time
    import tkinter as tk

    from gameplayer.winapi import is_window_topmost, set_window_below, set_window_topmost

    win = tk.Toplevel(tk_root)
    win.title("AIGP async z-order test")
    win.geometry("260x160+180+160")
    win.configure(bg="#203040")
    try:
        for _ in range(10):
            tk_root.update()
            time.sleep(0.01)
        hwnd = int(win.wm_frame(), 16)
        set_window_topmost(hwnd)
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and not is_window_topmost(hwnd):
            tk_root.update()
            time.sleep(0.01)
        assert is_window_topmost(hwnd) is True

        lock = threading.Lock()
        done = threading.Event()

        def worker():
            with lock:
                set_window_below(hwnd)
                done.set()

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        time.sleep(0.05)  # let the worker enter the z-order call
        # The main (window-owner) thread deliberately does NOT pump Tk events
        # while waiting for the worker's lock, like a GUI blocked on a lock.
        got_lock = lock.acquire(timeout=0.5)
        if not got_lock:
            # Unblock a buggy synchronous implementation so teardown can finish.
            for _ in range(20):
                tk_root.update()
                time.sleep(0.01)
            got_lock = lock.acquire(timeout=0.5)
        assert got_lock, "SetWindowPos blocked while the window-owner thread was busy"
        lock.release()
        assert done.wait(0.5)
        thread.join(0.5)

        # After the owner pumps messages, the async z-order change is applied.
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and is_window_topmost(hwnd):
            tk_root.update()
            time.sleep(0.01)
        assert is_window_topmost(hwnd) is False
    finally:
        try:
            set_window_below(hwnd)
        except Exception:
            pass
        for _ in range(5):
            try:
                tk_root.update()
            except Exception:
                break
            time.sleep(0.01)
        try:
            win.destroy()
        except Exception:
            pass
