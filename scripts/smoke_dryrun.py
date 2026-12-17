"""Dry-run smoke against a real local Ollama server with a fake Tk game window.

Uses ``DryRunInputBackend`` (records the input timeline instead of sending
real input), ``max_steps=2`` and a short Thai goal. Reports steps, tool calls,
per-turn latency, final status and verifies that the run log + frames were
written under the app runs directory.

Run:  .\.venv\Scripts\python.exe scripts\smoke_dryrun.py [model]
"""
from __future__ import annotations

import sys
import time
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gameplayer.capture import make_capture  # noqa: E402
from gameplayer.config import AppConfig, data_dir  # noqa: E402
from gameplayer.input_backend import DryRunInputBackend  # noqa: E402
from gameplayer.ollama import OllamaClient  # noqa: E402
from gameplayer.orchestrator import Orchestrator  # noqa: E402
from gameplayer.profiles import Profile  # noqa: E402
from gameplayer.skills.packs import build_registry  # noqa: E402
from gameplayer.store import RunStore  # noqa: E402
from gameplayer.winapi import RealForeground, enable_dpi_awareness, set_foreground_hwnd  # noqa: E402

enable_dpi_awareness()

GOAL = "ทดสอบ: เดินหน้า 1 วินาที"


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
        print("[SKIP] dry-run smoke requires Windows desktop")
        return 0
    model = sys.argv[1] if len(sys.argv) > 1 else "qwen3.5:4b"
    cfg = AppConfig(
        model=model,
        max_steps=2,
        max_job_minutes=2.0,
        cycle_min_delay_ms=300,
        think=False,
    )
    runs_dir = data_dir() / "runs"
    client = OllamaClient(cfg.ollama_url, float(cfg.request_timeout_s))
    try:
        models = client.list_models()
    except Exception as exc:
        print(f"[FAIL] cannot reach Ollama at {cfg.ollama_url}: {exc}")
        client.close()
        return 2
    names = [m.name for m in models]
    if model not in names:
        print(f"[FAIL] model '{model}' not installed. Available: {names}")
        client.close()
        return 2
    caps = client.capabilities(model)
    print(f"model={model} caps={caps} runs_dir={runs_dir}")
    if "vision" not in caps or "tools" not in caps:
        print(f"[FAIL] model '{model}' lacks vision/tools: {caps}")
        client.close()
        return 2

    # ---- fake game window ----
    root = tk.Tk()
    root.title("Minecraft-like test window")
    root.geometry("640x400+140+140")
    root.configure(bg="#7fb3d5")
    canvas = tk.Canvas(root, width=640, height=400, bg="#7fb3d5", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    canvas.create_rectangle(0, 260, 640, 400, fill="#4f8a3d", outline="")
    canvas.create_rectangle(520, 120, 600, 220, fill="#8d6e63", outline="#5d4037", width=3)
    canvas.create_text(320, 110, text="Minecraft-like test window", fill="#ffffff",
                       font=("Segoe UI", 22, "bold"))
    canvas.create_text(320, 165, text="fake game — dry run (no real input sent)", fill="#e8f4ff",
                       font=("Segoe UI", 13))
    root.update_idletasks()
    root.update()
    hwnd = int(root.wm_frame(), 16)
    try:
        root.lift()
        set_foreground_hwnd(hwnd, timeout_s=1.5)
        root.focus_force()
    except Exception:
        pass
    pump(root, 0.6)

    try:
        capture = make_capture(hwnd)
    except Exception as exc:
        print(f"[FAIL] capture init failed: {exc}")
        root.destroy()
        client.close()
        return 1

    backend = DryRunInputBackend()
    registry = build_registry()
    profile = Profile(id="generic", name="ทั่วไป (Generic)", packs=["generic"])
    events: list[tuple[str, dict]] = []

    def listener(name: str, payload: dict) -> None:
        events.append((name, dict(payload) if isinstance(payload, dict) else {"value": payload}))
        if name in ("banner", "tool", "question"):
            print(f"  event {name}: {payload}")

    store = RunStore(runs_dir, keep=int(cfg.runs_to_keep))
    foreground = RealForeground()
    orch = Orchestrator(
        config=cfg,
        profile=profile,
        target_hwnd=hwnd,
        target_title="Minecraft-like test window",
        capture=capture,
        input_backend=backend,
        client=client,
        registry=registry,
        store=store,
        foreground=foreground,
        listener=listener,
    )
    orch.start()
    started = orch.start_job(GOAL)
    print(f"start_job={started} capture_kind={capture.kind} goal={GOAL!r}")
    t0 = time.monotonic()
    final: dict | None = None
    deadline = t0 + 90.0
    timed_out = False
    while time.monotonic() < deadline:
        pump(root, 0.05)
        done_events = [p for n, p in events if n == "done"]
        if done_events:
            final = done_events[-1]
            break
        snap = orch.snapshot()
        if snap["state"] == "paused":
            print(f"paused: {snap.get('pause_reason')} — {snap.get('pause_message')}")
            orch.cancel()
            pump(root, 0.4)
            done_events = [p for n, p in events if n == "done"]
            if done_events:
                final = done_events[-1]
            break
    else:
        timed_out = True
        print("timeout waiting for job to finish; cancelling")
        orch.cancel()
        pump(root, 0.4)
        done_events = [p for n, p in events if n == "done"]
        if done_events:
            final = done_events[-1]
    elapsed = time.monotonic() - t0

    snap = orch.snapshot()
    tools = [
        (p.get("name"), p.get("args"), (p.get("result") or {}).get("ok"))
        for n, p in events if n == "tool"
    ]
    turns = [
        (p.get("step"), (p.get("text") or "").replace("\n", " ")[:70], round(float(p.get("duration_ms") or 0.0)))
        for n, p in events if n == "model_text"
    ]
    print(f"elapsed={elapsed:.1f}s state={snap['state']} steps={snap['steps']} timed_out={timed_out}")
    print(f"tools ({len(tools)}): {tools}")
    for step, text, ms in turns:
        print(f"  turn step={step} latency={ms}ms text={text!r}")
    print(f"dry_run timeline events: {len(backend.timeline)}")
    if backend.timeline:
        print("  timeline sample:", [(k, v) for _, k, v in backend.timeline[:12]])
    print(f"final: {final}")

    # find this run's directory via summary/start entry
    store_after = RunStore(runs_dir, keep=int(cfg.runs_to_keep))
    run_dir = store_after.latest_dir()
    ok_log = bool(run_dir and (run_dir / "run.jsonl").exists())
    frames = sorted((run_dir / "frames").glob("*.jpg")) if run_dir else []
    jsonl_lines = 0
    if ok_log and run_dir is not None:
        jsonl_lines = len((run_dir / "run.jsonl").read_text(encoding="utf-8").splitlines())
    print(f"run_dir={run_dir}")
    print(f"run.jsonl={ok_log} lines={jsonl_lines} frames={len(frames)}")

    try:
        orch.shutdown()
    except Exception as exc:
        print(f"shutdown error: {exc}")
    try:
        client.close()
    except Exception:
        pass
    try:
        capture.close()
    except Exception:
        pass
    try:
        root.destroy()
    except Exception:
        pass

    passed = ok_log and len(frames) >= 1 and not (timed_out and final is None and snap["state"] != "idle")
    print("[PASS]" if passed else "[FAIL]", "dry-run smoke")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
