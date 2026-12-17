"""Global emergency-stop hotkey (low-level keyboard hook on Windows)."""
from __future__ import annotations

import ctypes
import os
import threading
from typing import Callable

from . import winapi

WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
WH_KEYBOARD_LL = 13


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", ctypes.c_uint32),
        ("scanCode", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


def hotkey_vk(name: str) -> int | None:
    """Map a hotkey name such as "f9" to its Windows virtual-key code."""
    return winapi.hotkey_name_to_vk(name)


def is_trigger_event(vk: int, expected_vk: int, msg: int, active: bool) -> bool:
    """Pure predicate used by the hook: key-down of the watched key while active."""
    if not active:
        return False
    if not expected_vk or int(expected_vk) <= 0:
        return False
    if int(vk) != int(expected_vk):
        return False
    return int(msg) in (WM_KEYDOWN, WM_SYSKEYDOWN)


def _call_next_hook(n_code: int, w_param: int, l_param: int) -> int:
    if os.name != "nt":
        return 0
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        fn = user32.CallNextHookEx
        fn.restype = ctypes.c_ssize_t
        fn.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
        return int(fn(None, int(n_code), int(w_param), int(l_param)))
    except Exception:
        return 0


class GlobalHotkey:
    """Runs a WH_KEYBOARD_LL hook on a dedicated thread.

    ``set_active(True)`` arms the hotkey (called while a job is running);
    pressing the configured key then invokes ``callback`` from the hook
    thread and swallows that key-down so the game does not also receive it.
    All other events chain to the next hook.
    """

    def __init__(self, vk: int, callback: Callable[[], None]) -> None:
        self._vk = int(vk or 0)
        self._callback = callback
        self._active = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._start_error: OSError | None = None
        self._thread_id = 0
        self._hhook = None
        self._proc = None
        self._user32 = None
        self._kernel32 = None

    # ------------------------------------------------------------------ state
    def set_active(self, active: bool) -> None:
        if active:
            self._active.set()
        else:
            self._active.clear()

    def is_active(self) -> bool:
        return self._active.is_set()

    def is_alive(self) -> bool:
        t = self._thread
        return bool(t is not None and t.is_alive())

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._ready.clear()
            self._start_error = None
            thread = threading.Thread(target=self._run, name="gameplayer-hotkey", daemon=True)
            self._thread = thread
        thread.start()
        if not self._ready.wait(3.0):
            raise OSError("hotkey hook thread did not become ready")
        if self._start_error is not None:
            err = self._start_error
            with self._lock:
                self._thread = None
            raise err

    def stop(self) -> None:
        with self._lock:
            thread = self._thread
            tid = self._thread_id
        if thread is None:
            return
        if os.name == "nt" and tid:
            try:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.PostThreadMessageW.argtypes = [
                    ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t,
                ]
                user32.PostThreadMessageW.restype = ctypes.c_int
                user32.PostThreadMessageW(int(tid), WM_QUIT, 0, 0)
            except Exception:
                pass
        if thread is not threading.current_thread():
            thread.join(1.5)
        # If the loop did not exit (e.g. message queue was never created),
        # remove the hook from here so the callback cannot fire any more.
        if thread.is_alive() and os.name == "nt":
            self._unhook()
            thread.join(0.5)
        with self._lock:
            if self._thread is thread:
                self._thread = None
            self._thread_id = 0
            self._hhook = None
            self._proc = None

    def _unhook(self) -> None:
        hhook = self._hhook
        user32 = self._user32
        if hhook and user32 is not None:
            try:
                user32.UnhookWindowsHookEx(hhook)
            except Exception:
                pass
        self._hhook = None

    # ------------------------------------------------------------------ thread
    def _run(self) -> None:
        if os.name != "nt":
            self._start_error = OSError("global hotkey is only supported on Windows")
            self._ready.set()
            return
        try:
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._user32 = user32
            self._kernel32 = kernel32

            kernel32.GetCurrentThreadId.restype = wintypes.DWORD
            self._thread_id = int(kernel32.GetCurrentThreadId())

            msg = wintypes.MSG()
            # Make sure this thread owns a message queue before anyone posts to it.
            user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)

            hook_proc_type = ctypes.WINFUNCTYPE(
                ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t
            )

            def _callback(n_code, w_param, l_param):
                try:
                    return self.hook_proc(n_code, w_param, l_param)
                except Exception:
                    return 0

            proc = hook_proc_type(_callback)
            user32.SetWindowsHookExW.argtypes = [ctypes.c_int, hook_proc_type, ctypes.c_void_p, wintypes.DWORD]
            user32.SetWindowsHookExW.restype = ctypes.c_void_p
            user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
            user32.CallNextHookEx.restype = ctypes.c_ssize_t
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
            user32.GetMessageW.restype = ctypes.c_int
            user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
            user32.UnhookWindowsHookEx.restype = ctypes.c_int

            hhook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, proc, None, 0)
            if not hhook:
                err = ctypes.get_last_error()
                self._start_error = OSError(f"SetWindowsHookExW failed (error {err})")
                self._ready.set()
                return
            self._proc = proc
            self._hhook = hhook
            self._ready.set()
            try:
                while True:
                    ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                    if ret <= 0:
                        break
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
            finally:
                try:
                    user32.UnhookWindowsHookEx(hhook)
                except Exception:
                    pass
                self._hhook = None
                self._thread_id = 0
        except OSError as exc:
            self._start_error = exc
            self._ready.set()
        except Exception as exc:  # pragma: no cover - defensive
            self._start_error = OSError(str(exc))
            self._ready.set()

    # ------------------------------------------------------------------ hook
    def hook_proc(self, n_code: int, w_param: int, l_param: int) -> int:
        if int(n_code) == 0 and l_param:
            vk = 0
            try:
                vk = int(ctypes.cast(int(l_param), ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents.vkCode)
            except Exception:
                vk = 0
            if is_trigger_event(vk, self._vk, int(w_param), self._active.is_set()):
                try:
                    self._callback()
                except Exception:
                    pass
                # Swallow the hotkey while a job is active so the game does not
                # also receive the emergency-stop key.
                return 1
        return _call_next_hook(int(n_code), int(w_param), int(l_param))
