"""Window capture backends: Windows Graphics Capture (primary) and mss (fallback)."""
from __future__ import annotations

import sys
import threading
import time
from abc import ABC, abstractmethod
from typing import Callable

from PIL import Image

from .models import Frame, Rect
from .winapi import (
    client_rect_on_screen,
    extended_frame_bounds,
    is_window,
    print_window_client_bgra,
)


class CaptureError(RuntimeError):
    """Raised when a frame cannot be captured from the target window."""


class CaptureBackend(ABC):
    kind: str = "base"

    @abstractmethod
    def grab(self) -> Frame: ...

    @abstractmethod
    def close(self) -> None: ...


class MssCapture(CaptureBackend):
    """Captures the window's client area from the visible desktop via mss.

    Only works when the target window is actually visible on screen (not
    occluded by other windows and not minimized). Works for borderless /
    transparent overlays that WGC may miss.
    """

    kind = "mss"

    def __init__(self, hwnd: int, rect_provider: Callable[[int], Rect | None] = client_rect_on_screen) -> None:
        self.hwnd = int(hwnd)
        self._rect_provider = rect_provider

    def grab(self) -> Frame:
        rect = self._rect_provider(self.hwnd)
        if rect is None or rect.width <= 0 or rect.height <= 0:
            raise CaptureError("window has no visible client area (minimized, closed or invalid)")
        try:
            import mss

            mss_cls = getattr(mss, "MSS", None) or mss.mss
            with mss_cls() as sct:
                raw = sct.grab({"left": rect.x, "top": rect.y, "width": rect.width, "height": rect.height})
        except Exception as exc:
            raise CaptureError(f"mss capture failed: {exc}") from exc
        try:
            image = Image.frombytes("RGB", raw.size, raw.rgb)
        except Exception as exc:
            raise CaptureError(f"mss frame decode failed: {exc}") from exc
        return Frame(image=image, timestamp=time.time(), client_rect=rect, source="mss")

    def close(self) -> None:
        return None


def _image_from_bgra(raw: bytes, width: int, height: int) -> Image.Image:
    return Image.frombytes("RGB", (width, height), raw, "raw", "BGRX", 0, 1)


def _is_blank_thumbnail(image: Image.Image) -> bool:
    """True for all-black / all-white images (PrintWindow failed to draw)."""
    try:
        extrema = image.getextrema()
    except Exception:
        return False
    return all(lo == hi == 0 for lo, hi in extrema) or all(lo == hi == 255 for lo, hi in extrema)


def _thumbnail_via_printwindow(hwnd: int) -> Image.Image | None:
    printed = print_window_client_bgra(hwnd)
    if not printed:
        return None
    raw, width, height = printed
    try:
        image = _image_from_bgra(raw, width, height)
    except Exception:
        return None
    return None if _is_blank_thumbnail(image) else image


def _thumbnail_via_wgc(hwnd: int) -> Image.Image | None:
    capture = None
    try:
        capture = WGCCapture(hwnd)
        return capture.grab().image.copy()
    except Exception:
        return None
    finally:
        if capture is not None:
            try:
                capture.close()
            except Exception:
                pass


def grab_window_thumbnail(hwnd: int, max_size: tuple[int, int] = (288, 162)) -> Image.Image | None:
    """Best-effort thumbnail of a window's own client area.

    Prefers PrintWindow (fast, render-full-content) then a brief WGC session,
    both of which capture the target window itself, so an always-on-top app or
    other window covering the target never leaks into the thumbnail. mss is
    only a last resort for windows neither method can render.
    """
    try:
        hwnd = int(hwnd)
    except (TypeError, ValueError):
        return None
    if hwnd <= 0 or not is_window(hwnd):
        return None
    image: Image.Image | None = None
    for getter in (_thumbnail_via_printwindow, _thumbnail_via_wgc):
        try:
            image = getter(hwnd)
        except Exception:
            image = None
        if image is not None and image.width > 0 and image.height > 0:
            break
    if image is None:
        capture = MssCapture(hwnd)
        try:
            frame = capture.grab()
        except Exception:
            return None
        finally:
            capture.close()
        image = frame.image.copy()
    image.thumbnail(max_size)
    return image


class WGCCapture(CaptureBackend):
    """Captures a single window (even when occluded) with Windows Graphics Capture."""

    kind = "wgc"

    def __init__(self, hwnd: int, rect_provider: Callable[[int], Rect | None] = client_rect_on_screen) -> None:
        self.hwnd = int(hwnd)
        self._rect_provider = rect_provider
        self._cv = threading.Condition(threading.Lock())
        self._latest: tuple[int, Image.Image] | None = None
        self._seq = 0
        self._grabbed_seq = 0
        self._closed = False
        self._session_closed = False
        self._control = None
        self._started = False
        if sys.platform != "win32":
            raise CaptureError("Windows Graphics Capture is only available on Windows")
        try:
            import windows_capture
        except Exception as exc:
            raise CaptureError(f"windows-capture is not available: {exc}") from exc
        try:
            capture = windows_capture.WindowsCapture(
                cursor_capture=False,
                draw_border=False,
                window_hwnd=self.hwnd,
            )

            def on_frame_arrived(frame, _control):
                try:
                    buf = frame.frame_buffer  # BGRA numpy array (h, w, 4)
                    rgb = buf[:, :, [2, 1, 0]].copy()
                    image = Image.fromarray(rgb, "RGB")
                except Exception:
                    return
                with self._cv:
                    self._seq += 1
                    self._latest = (self._seq, image)
                    self._cv.notify_all()

            def on_closed():
                with self._cv:
                    self._session_closed = True
                    self._cv.notify_all()

            capture.frame_handler = on_frame_arrived
            capture.closed_handler = on_closed
            self._control = capture.start_free_threaded()
            self._started = True
        except CaptureError:
            raise
        except Exception as exc:
            raise CaptureError(f"could not start Windows Graphics Capture: {exc}") from exc

    def grab(self) -> Frame:
        if not self._started:
            raise CaptureError("capture session is not running")
        started = time.monotonic()
        stale_deadline = started + 0.35
        hard_deadline = started + 1.0
        with self._cv:
            while True:
                latest = self._latest
                if latest is not None and latest[0] > self._grabbed_seq:
                    self._grabbed_seq = latest[0]
                    image = latest[1].copy()
                    break
                if self._session_closed:
                    if latest is not None:
                        self._grabbed_seq = latest[0]
                        image = latest[1].copy()
                        break
                    raise CaptureError("capture session closed (window closed)")
                now = time.monotonic()
                if latest is not None and now >= stale_deadline:
                    # Screen is static; WGC only delivers frames on change.
                    self._grabbed_seq = latest[0]
                    image = latest[1].copy()
                    break
                if now >= hard_deadline:
                    raise CaptureError("timed out waiting for the first captured frame")
                self._cv.wait(min(0.05, stale_deadline - now if latest is not None else hard_deadline - now) + 0.001)
        rect = self._rect_provider(self.hwnd)
        if rect is None:
            rect = Rect(0, 0, image.width, image.height)
        else:
            # WGC delivers the whole window surface (title bar + borders).
            # Crop to the client area so the image matches client_rect, which
            # is what click_at coordinates are mapped against.
            try:
                wrect = extended_frame_bounds(self.hwnd)
                if wrect is not None:
                    left = rect.x - wrect.x
                    top = rect.y - wrect.y
                    right = left + rect.width
                    bottom = top + rect.height
                    if (
                        left >= 0
                        and top >= 0
                        and right <= image.width
                        and bottom <= image.height
                        and (rect.width, rect.height) != image.size
                    ):
                        image = image.crop((left, top, right, bottom))
            except Exception:
                pass
        return Frame(image=image, timestamp=time.time(), client_rect=rect, source="wgc")

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        control = self._control
        self._control = None
        self._started = False
        if control is not None:
            try:
                control.stop()
            except Exception:
                pass
            try:
                control.wait()
            except Exception:
                pass


def make_capture(hwnd: int, prefer_wgc: bool = True) -> CaptureBackend:
    """Build the best available capture backend for ``hwnd``.

    Tries WGC first (works when occluded, as long as the window is not
    minimized) and falls back to mss (desktop copy of the client area).
    """
    errors: list[str] = []
    if prefer_wgc:
        try:
            return WGCCapture(hwnd)
        except Exception as exc:
            errors.append(f"wgc: {exc}")
    try:
        rect = client_rect_on_screen(int(hwnd))
        if rect is None:
            raise CaptureError("window is closed, minimized or has no client area")
        return MssCapture(hwnd)
    except Exception as exc:
        errors.append(f"mss: {exc}")
    raise CaptureError("no usable capture backend (" + "; ".join(errors) + ")")
