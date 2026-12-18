"""Capture backend tests using a real Tk window."""
from __future__ import annotations

import sys
import time
import tkinter as tk

import pytest

from gameplayer.capture import CaptureError, MssCapture, WGCCapture, make_capture

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


@pytest.fixture
def tk_window(tk_root):
    # ``tk_root`` comes from tests/conftest.py (one shared Tk interpreter per session).
    root = tk_root
    root.title("AIGP capture test")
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


def test_grab_window_thumbnail_downscales_or_none(tk_window):
    from gameplayer.capture import grab_window_thumbnail

    root, hwnd = tk_window
    _pump(root, 0.1)
    thumb = grab_window_thumbnail(hwnd, max_size=(80, 60))
    assert thumb is not None
    assert thumb.width <= 80 and thumb.height <= 60
    assert grab_window_thumbnail(0) is None


def test_thumbnail_ignores_covering_always_on_top_window(tk_root):
    import tkinter as tk

    from gameplayer.capture import grab_window_thumbnail
    from gameplayer.winapi import set_window_topmost, set_window_below

    root = tk_root
    game = tk.Toplevel(root)
    game.title("AIGP game under test")
    game.geometry("300x200+120+140")
    game.configure(bg="#203040")
    cover = tk.Toplevel(root)
    cover.title("AIGP covering app")
    cover.geometry("320x220+110+130")
    cover.configure(bg="#c02020")
    try:
        _pump(root, 0.4)
        game_hwnd = int(game.wm_frame(), 16)
        cover_hwnd = int(cover.wm_frame(), 16)
        set_window_topmost(cover_hwnd)
        _pump(root, 0.2)
        thumb = grab_window_thumbnail(game_hwnd, max_size=(160, 120))
        assert thumb is not None
        r, g, b = thumb.convert("RGB").getpixel((thumb.width // 2, thumb.height // 2))
        # the game's dark blue background, not the red cover window
        assert b > r and b > 40 and r < 100
    finally:
        try:
            set_window_below(cover_hwnd)
        except Exception:
            pass
        for w in (cover, game):
            try:
                w.destroy()
            except tk.TclError:
                pass


def test_win32_topmost_guard_lowers_without_stealing_focus(tk_root):
    import tkinter as tk

    from gameplayer.winapi import (
        client_rect_on_screen,
        get_foreground_hwnd,
        is_window_topmost,
        root_window_at_point,
        set_foreground_hwnd,
        set_window_below,
        set_window_topmost,
    )

    root = tk_root
    game = tk.Toplevel(root)
    game.title("AIGP target game")
    game.geometry("300x200+120+140")
    game.configure(bg="#203040")
    cover = tk.Toplevel(root)
    cover.title("AIGP topmost app")
    cover.geometry("360x260+90+110")
    cover.configure(bg="#c02020")
    try:
        _pump(root, 0.4)
        game_hwnd = int(game.wm_frame(), 16)
        cover_hwnd = int(cover.wm_frame(), 16)
        set_window_topmost(cover_hwnd)
        set_foreground_hwnd(game_hwnd)
        _pump(root, 0.2)
        rect = client_rect_on_screen(game_hwnd)
        assert rect is not None
        px, py = rect.x + rect.width // 2, rect.y + rect.height // 2
        assert root_window_at_point(px, py) == cover_hwnd

        # guard suspend: app no longer intercepts the click, focus stays on game
        assert set_window_below(cover_hwnd)
        _pump(root, 0.15)
        assert is_window_topmost(cover_hwnd) is False
        assert root_window_at_point(px, py) == game_hwnd
        assert get_foreground_hwnd() == game_hwnd

        # guard restore: app visible on top again, game still owns the foreground
        assert set_window_topmost(cover_hwnd)
        _pump(root, 0.15)
        assert is_window_topmost(cover_hwnd) is True
        assert root_window_at_point(px, py) == cover_hwnd
        assert get_foreground_hwnd() == game_hwnd
    finally:
        try:
            set_window_below(cover_hwnd)
        except Exception:
            pass
        for w in (cover, game):
            try:
                w.destroy()
            except tk.TclError:
                pass
