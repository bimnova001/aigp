"""Thin Win32 helpers via ctypes: windows, focus, client rects, process names."""
from __future__ import annotations

import os
import sys
import time

from .models import Rect, WindowInfo

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        _dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:  # pragma: no cover
        _dwmapi = None

    class _RECT(ctypes.Structure):
        _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

    class _POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    _user32.GetForegroundWindow.argtypes = ()
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _user32.BringWindowToTop.argtypes = (wintypes.HWND,)
    _user32.BringWindowToTop.restype = wintypes.BOOL
    _user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    _user32.ShowWindow.restype = wintypes.BOOL
    _user32.IsWindow.argtypes = (wintypes.HWND,)
    _user32.IsWindow.restype = wintypes.BOOL
    _user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.IsIconic.argtypes = (wintypes.HWND,)
    _user32.IsIconic.restype = wintypes.BOOL
    _user32.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(_RECT))
    _user32.GetClientRect.restype = wintypes.BOOL
    _user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(_RECT))
    _user32.GetWindowRect.restype = wintypes.BOOL
    _user32.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(_POINT))
    _user32.ClientToScreen.restype = wintypes.BOOL
    _user32.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
    _user32.GetWindowLongW.restype = wintypes.LONG
    _user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.AttachThreadInput.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.BOOL)
    _user32.AttachThreadInput.restype = wintypes.BOOL
    _user32.SetFocus.argtypes = (wintypes.HWND,)
    _user32.SetFocus.restype = wintypes.HWND
    _user32.EnumWindows.argtypes = (_WNDENUMPROC, wintypes.LPARAM)
    _user32.EnumWindows.restype = wintypes.BOOL
    _user32.SetProcessDPIAware.argtypes = ()
    _user32.SetProcessDPIAware.restype = wintypes.BOOL
    _user32.SetWindowPos.argtypes = (
        wintypes.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_uint,
    )
    _user32.SetWindowPos.restype = wintypes.BOOL
    _user32.PrintWindow.argtypes = (wintypes.HWND, wintypes.HDC, wintypes.UINT)
    _user32.PrintWindow.restype = wintypes.BOOL
    _user32.GetDC.argtypes = (wintypes.HWND,)
    _user32.GetDC.restype = wintypes.HDC
    _user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
    _user32.ReleaseDC.restype = ctypes.c_int
    _user32.WindowFromPoint.argtypes = (_POINT,)
    _user32.WindowFromPoint.restype = wintypes.HWND
    _user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    _user32.GetAncestor.restype = wintypes.HWND

    try:
        _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    except OSError:  # pragma: no cover - always present on Windows
        _gdi32 = None
    if _gdi32 is not None:
        _gdi32.CreateCompatibleDC.argtypes = (wintypes.HDC,)
        _gdi32.CreateCompatibleDC.restype = wintypes.HDC
        _gdi32.CreateDIBSection.argtypes = (
            wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
        )
        _gdi32.CreateDIBSection.restype = wintypes.HBITMAP
        _gdi32.SelectObject.argtypes = (wintypes.HDC, wintypes.HGDIOBJ)
        _gdi32.SelectObject.restype = wintypes.HGDIOBJ
        _gdi32.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
        _gdi32.DeleteObject.restype = wintypes.BOOL
        _gdi32.DeleteDC.argtypes = (wintypes.HDC,)
        _gdi32.DeleteDC.restype = wintypes.BOOL

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class _BITMAPINFO(ctypes.Structure):
        _fields_ = [
            ("bmiHeader", _BITMAPINFOHEADER),
            ("bmiColors", wintypes.DWORD * 1),
        ]

    _HWND_TOPMOST = ctypes.c_void_p(-1)
    _HWND_NOTOPMOST = ctypes.c_void_p(-2)
    _HWND_BOTTOM = ctypes.c_void_p(1)
    _SWP_NOSIZE = 0x0001
    _SWP_NOMOVE = 0x0002
    _SWP_NOACTIVATE = 0x0010
    _SWP_NOOWNERZORDER = 0x0200
    _SWP_ASYNCWINDOWPOS = 0x4000
    _GWL_EXSTYLE = -20
    _WS_EX_TOPMOST = 0x00000008
    _GA_ROOT = 2

    _kernel32.GetCurrentThreadId.argtypes = ()
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    _kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    )
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _kernel32.Process32FirstW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W))
    _kernel32.Process32FirstW.restype = wintypes.BOOL
    _kernel32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W))
    _kernel32.Process32NextW.restype = wintypes.BOOL

    if _dwmapi is not None:
        _dwmapi.DwmGetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
        _dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

    _GWL_EXSTYLE = -20
    _WS_EX_TOOLWINDOW = 0x00000080
    _DWMWA_CLOAKED = 14
    _SW_RESTORE = 9
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _TH32CS_SNAPPROCESS = 0x00000002
    _INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    def enable_dpi_awareness() -> None:
        """Make screen coordinates physical pixels (right for capture + absolute clicks)."""
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
            return
        except Exception:
            pass
        try:
            _user32.SetProcessDPIAware()
        except Exception:
            pass

    def get_foreground_hwnd() -> int:
        return int(_user32.GetForegroundWindow() or 0)

    def is_window(hwnd: int) -> bool:
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return False
        if hwnd <= 0:
            return False
        return bool(_user32.IsWindow(hwnd))

    def _force_foreground(hwnd: int) -> None:
        fg = int(_user32.GetForegroundWindow() or 0)
        cur_tid = int(_kernel32.GetCurrentThreadId())
        fg_tid = int(_user32.GetWindowThreadProcessId(fg, None)) if fg else 0
        target_tid = int(_user32.GetWindowThreadProcessId(hwnd, None))
        attached: list[int] = []
        for tid in {fg_tid, target_tid}:
            if tid and tid != cur_tid:
                if _user32.AttachThreadInput(cur_tid, tid, True):
                    attached.append(tid)
        try:
            _user32.BringWindowToTop(hwnd)
            _user32.SetForegroundWindow(hwnd)
            _user32.SetFocus(hwnd)
        finally:
            for tid in attached:
                _user32.AttachThreadInput(cur_tid, tid, False)

    def set_foreground_hwnd(hwnd: int, timeout_s: float = 1.0) -> bool:
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return False
        if not is_window(hwnd):
            return False
        if get_foreground_hwnd() == hwnd:
            return True
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, _SW_RESTORE)
        deadline = time.monotonic() + max(0.05, float(timeout_s))
        while True:
            if get_foreground_hwnd() == hwnd:
                return True
            _force_foreground(hwnd)
            if get_foreground_hwnd() == hwnd:
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)

    def client_rect_on_screen(hwnd: int) -> Rect | None:
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return None
        if not is_window(hwnd) or _user32.IsIconic(hwnd):
            return None
        rc = _RECT()
        if not _user32.GetClientRect(hwnd, ctypes.byref(rc)):
            return None
        width = int(rc.right - rc.left)
        height = int(rc.bottom - rc.top)
        if width <= 0 or height <= 0:
            return None
        pt = _POINT(0, 0)
        if not _user32.ClientToScreen(hwnd, ctypes.byref(pt)):
            return None
        return Rect(int(pt.x), int(pt.y), width, height)

    def window_rect(hwnd: int) -> Rect | None:
        """Outer window rectangle on screen (including title bar and borders)."""
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return None
        if not is_window(hwnd):
            return None
        rc = _RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            return None
        return Rect(int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top))

    def extended_frame_bounds(hwnd: int) -> Rect | None:
        """DWM visible frame bounds (excludes the invisible resize shadow margins).

        This is the region WGC delivers in its captured frames for a window.
        Falls back to ``window_rect`` when DWM is unavailable.
        """
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return None
        if _dwmapi is not None:
            rc = _RECT()
            res = _dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rc), ctypes.sizeof(rc))
            if res == 0 and rc.right > rc.left and rc.bottom > rc.top:
                return Rect(int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top))
        return window_rect(hwnd)

    def print_window_client_bgra(hwnd: int) -> tuple[bytes, int, int] | None:
        """Render a window's client area into a 32-bit top-down BGRA buffer.

        Uses ``PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)`` so the window's
        own content is captured even when another window (for example our
        always-on-top app) covers it. Returns ``(raw, width, height)`` or None.
        """
        if _gdi32 is None:
            return None
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return None
        if not is_window(hwnd) or _user32.IsIconic(hwnd):
            return None
        rc = _RECT()
        if not _user32.GetClientRect(hwnd, ctypes.byref(rc)):
            return None
        width = int(rc.right - rc.left)
        height = int(rc.bottom - rc.top)
        if width <= 0 or height <= 0 or width > 8192 or height > 8192:
            return None
        screen_dc = _user32.GetDC(0)
        if not screen_dc:
            return None
        mem_dc = None
        bitmap = None
        old_obj = None
        try:
            mem_dc = _gdi32.CreateCompatibleDC(screen_dc)
            if not mem_dc:
                return None
            bmi = _BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = width
            bmi.bmiHeader.biHeight = -height  # top-down rows
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = 0  # BI_RGB
            bits = ctypes.c_void_p()
            bitmap = _gdi32.CreateDIBSection(
                mem_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0
            )
            if not bitmap or not bits.value:
                return None
            old_obj = _gdi32.SelectObject(mem_dc, bitmap)
            # PW_CLIENTONLY (1) | PW_RENDERFULLCONTENT (2)
            if not _user32.PrintWindow(hwnd, mem_dc, 3):
                return None
            raw = ctypes.string_at(bits.value, width * height * 4)
            return raw, width, height
        except Exception:
            return None
        finally:
            try:
                if old_obj and mem_dc:
                    _gdi32.SelectObject(mem_dc, old_obj)
                if bitmap:
                    _gdi32.DeleteObject(bitmap)
                if mem_dc:
                    _gdi32.DeleteDC(mem_dc)
            except Exception:
                pass
            _user32.ReleaseDC(0, screen_dc)

    def _zorder_flags() -> int:
        # SWP_ASYNCWINDOWPOS posts the request to the thread that owns the
        # window instead of sending synchronous messages to it. The executor
        # thread calls the click guard while holding its lock; a synchronous
        # SetWindowPos (or SetWindowLongPtrW) targeting our Qt window would
        # wait for the GUI thread, which may be waiting on that same lock,
        # freezing the whole app ("Not Responding").
        return (
            _SWP_NOSIZE
            | _SWP_NOMOVE
            | _SWP_NOACTIVATE
            | _SWP_NOOWNERZORDER
            | _SWP_ASYNCWINDOWPOS
        )

    def set_window_below(hwnd: int) -> bool:
        """Drop topmost and send a window to the bottom without activating it."""
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return False
        if not is_window(hwnd):
            return False
        flags = _zorder_flags()
        _user32.SetWindowPos(hwnd, _HWND_NOTOPMOST, 0, 0, 0, 0, flags)
        return bool(_user32.SetWindowPos(hwnd, _HWND_BOTTOM, 0, 0, 0, 0, flags))

    def set_window_topmost(hwnd: int) -> bool:
        """Restore a window to the top of the topmost band without activating it."""
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return False
        if not is_window(hwnd):
            return False
        return bool(_user32.SetWindowPos(hwnd, _HWND_TOPMOST, 0, 0, 0, 0, _zorder_flags()))

    def is_window_topmost(hwnd: int) -> bool:
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return False
        if not is_window(hwnd):
            return False
        return bool(int(_user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)) & _WS_EX_TOPMOST)

    def root_window_at_point(x: int, y: int) -> int:
        """Root (top-level) window that would receive a click at screen (x, y)."""
        hwnd = _user32.WindowFromPoint(_POINT(int(x), int(y)))
        if not hwnd:
            return 0
        root = _user32.GetAncestor(hwnd, _GA_ROOT)
        return int(root or hwnd)

    def window_title(hwnd: int) -> str:
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return ""
        length = int(_user32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value

    def process_name_for_hwnd(hwnd: int) -> str:
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return ""
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not handle:
            return ""
        try:
            size = wintypes.DWORD(2048)
            buf = ctypes.create_unicode_buffer(size.value)
            if not _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return ""
            return os.path.basename(buf.value)
        finally:
            _kernel32.CloseHandle(handle)

    def list_process_names() -> list[str]:
        """Names of running processes (e.g. ``javaw.exe``), unique and sorted.

        Used by the GUI to offer a searchable process picker instead of making
        the user type an executable name from memory.
        """
        snap = _kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        if not snap or int(snap) == int(_INVALID_HANDLE_VALUE):
            return []
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        names: set[str] = set()
        try:
            ok = _kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                exe = str(entry.szExeFile)
                if exe:
                    names.add(exe)
                ok = _kernel32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            _kernel32.CloseHandle(snap)
        return sorted(names, key=str.lower)

    def _is_cloaked(hwnd: int) -> bool:
        if _dwmapi is None:
            return False
        cloaked = wintypes.DWORD(0)
        res = _dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        return res == 0 and cloaked.value != 0

    def list_windows(exclude_pid: int | None = None) -> list[WindowInfo]:
        if exclude_pid is None:
            exclude_pid = os.getpid()
        results: list[WindowInfo] = []

        def _callback(hwnd, _lparam):
            try:
                if not _user32.IsWindowVisible(hwnd):
                    return True
                ex_style = int(_user32.GetWindowLongW(hwnd, _GWL_EXSTYLE))
                if ex_style & _WS_EX_TOOLWINDOW:
                    return True
                if _is_cloaked(int(hwnd)):
                    return True
                title = window_title(int(hwnd))
                if not title.strip():
                    return True
                pid = wintypes.DWORD(0)
                _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if exclude_pid is not None and pid.value == exclude_pid:
                    return True
                proc = process_name_for_hwnd(int(hwnd))
                results.append(WindowInfo(hwnd=int(hwnd), title=title, process=proc))
            except Exception:
                pass
            return True

        try:
            _user32.EnumWindows(_WNDENUMPROC(_callback), 0)
        except Exception:
            pass
        results.sort(key=lambda w: (w.title.lower(), w.hwnd))
        return results

    _HOTKEY_VK = {
        **{f"f{i}": 0x6F + i for i in range(1, 13)},
        "esc": 0x1B,
        "escape": 0x1B,
        "pause": 0x13,
        "scroll_lock": 0x91,
        "scrolllock": 0x91,
        "insert": 0x2D,
        "delete": 0x2E,
        "home": 0x24,
        "end": 0x23,
        "page_up": 0x21,
        "pageup": 0x21,
        "page_down": 0x22,
        "pagedown": 0x22,
    }

    def hotkey_name_to_vk(name: str) -> int | None:
        key = str(name or "").strip().lower()
        return _HOTKEY_VK.get(key)

    class RealForeground:
        """ForegroundController backed by real Win32 window focus."""

        def check(self, hwnd: int) -> bool:
            return get_foreground_hwnd() == int(hwnd)

        def restore(self, hwnd: int) -> bool:
            return set_foreground_hwnd(hwnd)

        def exists(self, hwnd: int) -> bool:
            return is_window(hwnd)

else:  # pragma: no cover - non-Windows fallback stubs

    def enable_dpi_awareness() -> None:
        return None

    def get_foreground_hwnd() -> int:
        return 0

    def is_window(hwnd: int) -> bool:
        return False

    def set_foreground_hwnd(hwnd: int, timeout_s: float = 1.0) -> bool:
        return False

    def client_rect_on_screen(hwnd: int) -> Rect | None:
        return None

    def window_rect(hwnd: int) -> Rect | None:
        return None

    def extended_frame_bounds(hwnd: int) -> Rect | None:
        return None

    def print_window_client_bgra(hwnd: int) -> tuple[bytes, int, int] | None:
        return None

    def set_window_below(hwnd: int) -> bool:
        return False

    def set_window_topmost(hwnd: int) -> bool:
        return False

    def is_window_topmost(hwnd: int) -> bool:
        return False

    def root_window_at_point(x: int, y: int) -> int:
        return 0

    def window_title(hwnd: int) -> str:
        return ""

    def process_name_for_hwnd(hwnd: int) -> str:
        return ""

    def list_windows(exclude_pid: int | None = None) -> list[WindowInfo]:
        return []

    def list_process_names() -> list[str]:
        return []

    def hotkey_name_to_vk(name: str) -> int | None:
        return None

    class RealForeground:
        def check(self, hwnd: int) -> bool:
            return False

        def restore(self, hwnd: int) -> bool:
            return False

        def exists(self, hwnd: int) -> bool:
            return False
