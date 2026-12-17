"""Global F9-style emergency stop hotkey tests."""
from __future__ import annotations

import threading
import time

import pytest

from gameplayer.hotkey import GlobalHotkey, WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, is_trigger_event


def test_is_trigger_event_matrix():
    expected = 0x78  # F9
    assert is_trigger_event(expected, expected, WM_KEYDOWN, True) is True
    assert is_trigger_event(expected, expected, WM_SYSKEYDOWN, True) is True
    # key up never triggers
    assert is_trigger_event(expected, expected, WM_KEYUP, False) is False
    assert is_trigger_event(expected, expected, WM_KEYUP, True) is False
    # other key
    assert is_trigger_event(0x41, expected, WM_KEYDOWN, True) is False
    # inactive hotkey
    assert is_trigger_event(expected, expected, WM_KEYDOWN, False) is False
    # invalid expected vk
    assert is_trigger_event(expected, 0, WM_KEYDOWN, True) is False


def test_set_active_defaults_and_toggles():
    called: list[int] = []
    hk = GlobalHotkey(0x78, lambda: called.append(1))
    assert hk.is_active() is False
    hk.set_active(True)
    assert hk.is_active() is True
    hk.set_active(False)
    assert hk.is_active() is False
    assert called == []


def test_global_hotkey_start_stop_does_not_crash():
    import os

    if os.name != "nt":
        pytest.skip("Windows only")
    calls: list[float] = []
    hk = GlobalHotkey(0x78, lambda: calls.append(time.monotonic()))
    try:
        hk.start()
    except OSError as exc:
        pytest.skip(f"cannot install keyboard hook here: {exc}")
    try:
        assert hk.is_alive()
        hk.set_active(True)
        # starting twice is a no-op
        hk.start()
        assert hk.is_alive()
    finally:
        hk.stop()
    assert hk.is_alive() is False
    # stopping again is safe
    hk.stop()
    # no key was pressed in this headless test
    assert calls == []
    # can be restarted after stopping
    hk.start()
    assert hk.is_alive()
    hk.stop()
    assert hk.is_alive() is False


def test_hook_proc_triggers_only_when_active(monkeypatch):
    """Call hook_proc directly with a fake KBDLLHOOKSTRUCT pointer."""
    import ctypes
    import os

    if os.name != "nt":
        pytest.skip("Windows only")

    from gameplayer import hotkey as hk_mod

    triggered: list[int] = []
    hk = GlobalHotkey(0x78, lambda: triggered.append(1))
    # avoid calling the real CallNextHookEx in unit test
    monkeypatch.setattr(hk_mod, "_call_next_hook", lambda n, w, l: 0)

    class KBD(ctypes.Structure):
        _fields_ = [
            ("vkCode", ctypes.c_uint32),
            ("scanCode", ctypes.c_uint32),
            ("flags", ctypes.c_uint32),
            ("time", ctypes.c_uint32),
            ("dwExtraInfo", ctypes.c_void_p),
        ]

    ev = KBD(vkCode=0x78)
    ptr = ctypes.cast(ctypes.byref(ev), ctypes.c_void_p).value
    hk.set_active(True)
    res = hk.hook_proc(0, WM_KEYDOWN, ptr)
    assert res == 1  # swallowed while active
    assert triggered == [1]
    # key up: no trigger
    hk.hook_proc(0, WM_KEYUP, ptr)
    assert triggered == [1]
    # inactive: no trigger
    hk.set_active(False)
    hk.hook_proc(0, WM_KEYDOWN, ptr)
    assert triggered == [1]
    # nCode < 0 passes through
    hk.set_active(True)
    hk.hook_proc(-1, WM_KEYDOWN, ptr)
    assert triggered == [1]
    # another key does not trigger
    ev2 = KBD(vkCode=0x41)
    ptr2 = ctypes.cast(ctypes.byref(ev2), ctypes.c_void_p).value
    hk.hook_proc(0, WM_KEYDOWN, ptr2)
    assert triggered == [1]
