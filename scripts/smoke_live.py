"""Manual live smoke on a real Windows desktop.

Opens a benign Tk window, captures it with WGC and mss, saves processed frames
to ``smoke_out/wgc.jpg`` / ``smoke_out/mss.jpg`` and types text into an Entry
using the real SendInput backend. Prints PASS/FAIL per item.

Run:  .\.venv\Scripts\python.exe scripts\smoke_live.py
"""
from __future__ import annotations

import sys
import time
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gameplayer.capture import CaptureError, MssCapture, WGCCapture, make_capture  # noqa: E402
from gameplayer.imaging import process_frame  # noqa: E402
from gameplayer.input_backend import SendInputBackend  # noqa: E402
from gameplayer.winapi import enable_dpi_awareness, get_foreground_hwnd, set_foreground_hwnd  # noqa: E402

enable_dpi_awareness()

OUT_DIR = ROOT / "smoke_out"


def pump(root: tk.Tk, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            root.update()
        except tk.TclError:
            return
        time.sleep(0.02)


def main() -> int:
    if sys.platform != "win32":
        print("[SKIP] live smoke requires Windows")
        return 0
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results: list[tuple[str, str, str]] = []

    def record(topic: str, ok: bool | None, detail: str) -> None:
        tag = "PASS" if ok is True else ("FAIL" if ok is False else "SKIP")
        results.append((tag, topic, detail))
        print(f"[{tag}] {topic}: {detail}")

    root = tk.Tk()
    root.title("AIGP live smoke window")
    root.geometry("480x320+160+160")
    root.resizable(False, False)
    root.configure(bg="#1f3b57")

    canvas = tk.Canvas(root, width=480, height=320, bg="#1f3b57", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    canvas.create_rectangle(24, 180, 456, 296, fill="#2e7d32", outline="#a5d6a7", width=2)
    canvas.create_text(240, 70, text="AIGP LIVE SMOKE", fill="#ffffff", font=("Segoe UI", 22, "bold"))
    canvas.create_text(240, 110, text="capture target area", fill="#cfe8ff", font=("Segoe UI", 12))

    var = tk.StringVar()
    entry = tk.Entry(root, textvariable=var, font=("Segoe UI", 13))
    canvas.create_window(240, 145, window=entry, width=360, height=30)

    root.update_idletasks()
    root.update()
    hwnd = int(root.wm_frame(), 16)
    # Bring the window to the front so the mss screen-region capture sees it
    # (WGC captures the window itself even when occluded).
    try:
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
    except Exception:
        pass
    pump(root, 0.7)

    # ---- mss ----
    try:
        cap = MssCapture(hwnd)
        try:
            frame = cap.grab()
        finally:
            cap.close()
        processed = process_frame(frame.image, width=1024, quality=80, grid=True)
        (OUT_DIR / "mss.jpg").write_bytes(processed.jpeg)
        ok = abs(frame.image.width - 480) <= 8 and abs(frame.image.height - 320) <= 8
        record("mss capture", ok, f"{frame.image.width}x{frame.image.height} -> smoke_out/mss.jpg")
    except Exception as exc:
        record("mss capture", False, f"{type(exc).__name__}: {exc}")

    # ---- WGC ----
    try:
        cap = WGCCapture(hwnd)
        try:
            pump(root, 0.2)
            frame = cap.grab()
        finally:
            cap.close()
        processed = process_frame(frame.image, width=1024, quality=80, grid=True)
        (OUT_DIR / "wgc.jpg").write_bytes(processed.jpeg)
        ok = 440 <= frame.image.width <= 540 and 300 <= frame.image.height <= 420
        record("WGC capture", ok, f"{frame.image.width}x{frame.image.height} -> smoke_out/wgc.jpg")
    except CaptureError as exc:
        record("WGC capture", None, f"WGC unavailable ({exc}) — fallback mss verified above")

    # ---- make_capture (auto prefer WGC -> fallback mss) ----
    try:
        cap = make_capture(hwnd, prefer_wgc=True)
        try:
            pump(root, 0.15)
            frame = cap.grab()
        finally:
            cap.close()
        record("make_capture", True, f"kind={cap.kind} frame={frame.image.width}x{frame.image.height}")
    except Exception as exc:
        record("make_capture", False, f"{type(exc).__name__}: {exc}")

    # ---- SendInput typing ----
    try:
        root.lift()
        set_foreground_hwnd(hwnd, timeout_s=1.0)
        entry.focus_force()
        pump(root, 0.25)
        foreground = get_foreground_hwnd()
        if foreground != hwnd:
            record("SendInput type_text", None, f"window not in foreground (fg={foreground}, hwnd={hwnd})")
        else:
            target = "hello AIGP 123"
            SendInputBackend().type_text(target)
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline and var.get() != target:
                pump(root, 0.05)
            got = var.get()
            record("SendInput type_text", got == target, f"entry={got!r} expected={target!r}")
    except Exception as exc:
        record("SendInput type_text", False, f"{type(exc).__name__}: {exc}")

    try:
        root.destroy()
    except Exception:
        pass

    print("\nSummary:")
    fails = 0
    for tag, topic, detail in results:
        print(f"  {tag:4s} {topic}: {detail}")
        if tag == "FAIL":
            fails += 1
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
