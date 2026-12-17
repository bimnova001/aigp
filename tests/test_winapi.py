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
