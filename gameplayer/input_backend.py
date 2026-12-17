"""Keyboard/mouse input backends: DryRun (record only) and SendInput (real)."""
from __future__ import annotations

import math
import sys
import threading
import time
from typing import Any

MOUSE_TOKENS = ("mouse_left", "mouse_right", "mouse_middle")
_MOUSE_BUTTON_NAMES = {"mouse_left": "left", "mouse_right": "right", "mouse_middle": "middle"}


def _half_row(start_scan: int, letters: str, start_index: int = 0) -> dict[str, int]:
    return {ch: start_scan + i for i, ch in enumerate(letters, start_index)}


SCANCODES: dict[str, tuple[int, bool]] = {
    "esc": (0x01, False),
    "backspace": (0x0E, False),
    "tab": (0x0F, False),
    "enter": (0x1C, False),
    "ctrl": (0x1D, False),
    "shift": (0x2A, False),
    "space": (0x39, False),
    "f1": (0x3B, False), "f2": (0x3C, False), "f3": (0x3D, False), "f4": (0x3E, False),
    "f5": (0x3F, False), "f6": (0x40, False), "f7": (0x41, False), "f8": (0x42, False),
    "f9": (0x43, False), "f10": (0x44, False), "f11": (0x57, False), "f12": (0x58, False),
    "up": (0x48, True), "down": (0x50, True), "left": (0x4B, True), "right": (0x4D, True),
}
SCANCODES.update({k: (v, False) for k, v in _half_row(0x02, "1234567890").items()})
SCANCODES.update({k: (v, False) for k, v in _half_row(0x10, "qwertyuiop").items()})
SCANCODES.update({k: (v, False) for k, v in _half_row(0x1E, "asdfghjkl").items()})
SCANCODES.update({k: (v, False) for k, v in _half_row(0x2C, "zxcvbnm").items()})


def normalize_token(token: str) -> str:
    return str(token).strip().lower()


def is_mouse_token(token: str) -> bool:
    return normalize_token(token) in MOUSE_TOKENS


class BaseInputBackend:
    """Tracks pressed tokens and guarantees matched releases.

    Subclasses implement the ``_send_*`` hooks. All public methods are
    thread-safe: the same lock serializes input emission with ``release_all``.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._pressed: set[str] = set()

    # ---- public API -------------------------------------------------
    def press(self, token: str) -> None:
        t = normalize_token(token)
        with self._lock:
            if t in self._pressed:
                return
            self._send_press(t)
            self._pressed.add(t)

    def release(self, token: str) -> None:
        t = normalize_token(token)
        with self._lock:
            if t not in self._pressed:
                return
            try:
                self._send_release(t)
            finally:
                self._pressed.discard(t)

    def release_all(self) -> None:
        with self._lock:
            for token in list(self._pressed):
                try:
                    self._send_release(token)
                except Exception:
                    pass
                self._pressed.discard(token)

    def pressed(self) -> set[str]:
        with self._lock:
            return set(self._pressed)

    def move_rel(self, dx: float, dy: float) -> None:
        with self._lock:
            self._send_move_rel(float(dx), float(dy))

    def move_abs(self, x: int, y: int) -> None:
        with self._lock:
            self._send_move_abs(int(x), int(y))

    def wheel(self, amount: int) -> None:
        with self._lock:
            self._send_wheel(int(amount))

    def type_text(self, text: str) -> None:
        with self._lock:
            self._send_text(str(text))

    # ---- hooks ------------------------------------------------------
    def _send_press(self, token: str) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def _send_release(self, token: str) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def _send_move_rel(self, dx: float, dy: float) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def _send_move_abs(self, x: int, y: int) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def _send_wheel(self, amount: int) -> None:  # pragma: no cover - abstract
        raise NotImplementedError

    def _send_text(self, text: str) -> None:  # pragma: no cover - abstract
        raise NotImplementedError


class DryRunInputBackend(BaseInputBackend):
    """Records every input event into ``timeline`` instead of sending it."""

    def __init__(self) -> None:
        super().__init__()
        self._timeline: list[tuple[float, str, Any]] = []
        self._tl_lock = threading.Lock()

    @property
    def timeline(self) -> list[tuple[float, str, Any]]:
        with self._tl_lock:
            return list(self._timeline)

    def snapshot_timeline(self) -> list[tuple[float, str, Any]]:
        return self.timeline

    def _record(self, kind: str, value: Any) -> None:
        with self._tl_lock:
            self._timeline.append((time.monotonic(), kind, value))

    def _send_press(self, token: str) -> None:
        self._record("press", token)

    def _send_release(self, token: str) -> None:
        self._record("release", token)

    def _send_move_rel(self, dx: float, dy: float) -> None:
        self._record("move_rel", (dx, dy))

    def _send_move_abs(self, x: int, y: int) -> None:
        self._record("move_abs", (x, y))

    def _send_wheel(self, amount: int) -> None:
        self._record("wheel", amount)

    def _send_text(self, text: str) -> None:
        self._record("type", text)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _ULONG_PTR = ctypes.c_size_t

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", _ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
    _user32.SendInput.restype = wintypes.UINT
    _user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
    _user32.GetSystemMetrics.restype = ctypes.c_int

    _INPUT_MOUSE = 0
    _INPUT_KEYBOARD = 1
    _KEYEVENTF_EXTENDEDKEY = 0x0001
    _KEYEVENTF_KEYUP = 0x0002
    _KEYEVENTF_UNICODE = 0x0004
    _KEYEVENTF_SCANCODE = 0x0008

    _MOUSEEVENTF_MOVE = 0x0001
    _MOUSEEVENTF_LEFTDOWN = 0x0002
    _MOUSEEVENTF_LEFTUP = 0x0004
    _MOUSEEVENTF_RIGHTDOWN = 0x0008
    _MOUSEEVENTF_RIGHTUP = 0x0010
    _MOUSEEVENTF_MIDDLEDOWN = 0x0020
    _MOUSEEVENTF_MIDDLEUP = 0x0040
    _MOUSEEVENTF_WHEEL = 0x0800
    _MOUSEEVENTF_ABSOLUTE = 0x8000

    _BUTTON_FLAGS = {
        ("left", True): _MOUSEEVENTF_LEFTDOWN,
        ("left", False): _MOUSEEVENTF_LEFTUP,
        ("right", True): _MOUSEEVENTF_RIGHTDOWN,
        ("right", False): _MOUSEEVENTF_RIGHTUP,
        ("middle", True): _MOUSEEVENTF_MIDDLEDOWN,
        ("middle", False): _MOUSEEVENTF_MIDDLEUP,
    }

    _SM_XVIRTUALSCREEN, _SM_YVIRTUALSCREEN = 76, 77
    _SM_CXVIRTUALSCREEN, _SM_CYVIRTUALSCREEN = 78, 79


class SendInputBackend(BaseInputBackend):
    """Real keyboard/mouse injection through Win32 ``SendInput`` (scancodes)."""

    def __init__(self) -> None:
        super().__init__()
        if sys.platform != "win32":
            raise RuntimeError("SendInputBackend is only available on Windows")
        self._rem_x = 0.0
        self._rem_y = 0.0

    # ---- low-level helpers -----------------------------------------
    def _send_input(self, inp: "_INPUT") -> None:
        sent = _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
        if sent != 1:
            raise OSError(f"SendInput failed (error {ctypes.get_last_error()})")

    def _key_event(self, scan: int, extended: bool, up: bool) -> None:
        flags = _KEYEVENTF_SCANCODE
        if extended:
            flags |= _KEYEVENTF_EXTENDEDKEY
        if up:
            flags |= _KEYEVENTF_KEYUP
        inp = _INPUT(type=_INPUT_KEYBOARD)
        inp.u.ki = _KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
        self._send_input(inp)

    def _mouse_event(self, flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> None:
        inp = _INPUT(type=_INPUT_MOUSE)
        inp.u.mi = _MOUSEINPUT(dx=dx, dy=dy, mouseData=data & 0xFFFFFFFF, dwFlags=flags, time=0, dwExtraInfo=0)
        self._send_input(inp)

    # ---- hooks ------------------------------------------------------
    def _send_press(self, token: str) -> None:
        if token in MOUSE_TOKENS:
            self._mouse_event(_BUTTON_FLAGS[(_MOUSE_BUTTON_NAMES[token], True)])
            return
        if token not in SCANCODES:
            raise ValueError(f"unknown key token '{token}'")
        scan, ext = SCANCODES[token]
        self._key_event(scan, ext, up=False)

    def _send_release(self, token: str) -> None:
        if token in MOUSE_TOKENS:
            self._mouse_event(_BUTTON_FLAGS[(_MOUSE_BUTTON_NAMES[token], False)])
            return
        if token not in SCANCODES:
            raise ValueError(f"unknown key token '{token}'")
        scan, ext = SCANCODES[token]
        self._key_event(scan, ext, up=True)

    def _send_move_rel(self, dx: float, dy: float) -> None:
        nx = self._rem_x + dx
        ny = self._rem_y + dy
        ix = int(math.trunc(nx))
        iy = int(math.trunc(ny))
        self._rem_x = nx - ix
        self._rem_y = ny - iy
        if ix != 0 or iy != 0:
            self._mouse_event(_MOUSEEVENTF_MOVE, dx=ix, dy=iy)

    def _send_move_abs(self, x: int, y: int) -> None:
        vx = _user32.GetSystemMetrics(_SM_XVIRTUALSCREEN)
        vy = _user32.GetSystemMetrics(_SM_YVIRTUALSCREEN)
        vw = max(1, _user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN))
        vh = max(1, _user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN))
        nx = int(round((x - vx) * 65535 / max(1, vw - 1)))
        ny = int(round((y - vy) * 65535 / max(1, vh - 1)))
        nx = min(65535, max(0, nx))
        ny = min(65535, max(0, ny))
        self._mouse_event(_MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE, dx=nx, dy=ny)

    def _send_wheel(self, amount: int) -> None:
        self._mouse_event(_MOUSEEVENTF_WHEEL, data=amount * 120)

    def _send_text(self, text: str) -> None:
        for ch in text:
            for up in (False, True):
                flags = _KEYEVENTF_UNICODE | (_KEYEVENTF_KEYUP if up else 0)
                inp = _INPUT(type=_INPUT_KEYBOARD)
                inp.u.ki = _KEYBDINPUT(wVk=0, wScan=ord(ch), dwFlags=flags, time=0, dwExtraInfo=0)
                self._send_input(inp)
