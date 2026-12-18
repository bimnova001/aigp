"""Orchestrator: the supervisor state machine driving turns and control tools.

One worker thread owns the state machine. It captures the target window,
asks the VLM for the next decision, applies the returned tool calls (control
tools here, intents/actions through the Executor), and reacts to executor
events (finished / expired / rejected / focus_lost). The Executor keeps running
intents at ~60 Hz independently of the model turn loop.
"""
from __future__ import annotations

import json
import threading
import time
from collections import deque
from typing import Any, Callable, Protocol

from .capture import CaptureBackend
from .config import AppConfig
from .executor import Executor, ExecutorLimits, ExecutorMode
from .imaging import process_frame
from .input_backend import BaseInputBackend
from .models import ActiveIntentInfo, RunState
from .ollama import OllamaClient
from .profiles import Profile
from .prompts import (
    Conversation,
    build_system_prompt,
    build_tool_schemas,
    format_state_text,
    profile_prompt_info,
)
from .skills.registry import SkillRegistry
from .store import RunStore


# Loop guard: identical game actions are allowed twice in a row while the
# screenshot does not change; from the third time they are rejected with
# feedback instead of being executed, and after LOOP_PAUSE_AFTER consecutive
# repeats the job pauses so the user can take over.
REPEAT_ALLOW = 2
LOOP_PAUSE_AFTER = 5
_NON_ACTION_TOOLS = {"finish", "ask_user", "stop", "stop_all", "wait"}
_FRAME_SIG_SIZE = 16


def _frame_signature(image: Any) -> bytes:
    """Small grayscale signature used to detect an unchanged screenshot."""
    try:
        return image.convert("L").resize((_FRAME_SIG_SIZE, _FRAME_SIG_SIZE)).tobytes()
    except Exception:
        return b""


def _frames_match(a: bytes | None, b: bytes | None) -> bool:
    if not a or not b or len(a) != len(b):
        return False
    if a == b:
        return True
    total = 0
    for x, y in zip(a, b):
        total += abs(x - y)
    # tolerate tiny codec/antialias noise while ignoring real board changes
    return total <= 2 * len(a)


def _action_signature(name: str, args: Any) -> str:
    try:
        norm = json.dumps(args, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    except Exception:
        norm = repr(args)
    return f"{name}:{norm}"


class ForegroundController(Protocol):
    def check(self, hwnd: int) -> bool: ...
    def restore(self, hwnd: int) -> bool: ...
    def exists(self, hwnd: int) -> bool: ...


class Orchestrator:
    def __init__(
        self,
        *,
        config: AppConfig,
        profile: Profile,
        target_hwnd: int,
        target_title: str,
        capture: CaptureBackend,
        input_backend: BaseInputBackend,
        client: OllamaClient,
        registry: SkillRegistry,
        store: RunStore,
        foreground: ForegroundController,
        hotkey: Any = None,
        listener: Callable[[str, dict], None] | None = None,
        limits: ExecutorLimits | None = None,
        image_processor: Callable[..., Any] = process_frame,
    ) -> None:
        self._config = config
        self._profile = profile
        self._target_hwnd = int(target_hwnd)
        self._target_title = target_title
        self._capture = capture
        self._input_backend = input_backend
        self._client = client
        self._registry = registry
        self._store = store
        self._foreground = foreground
        self._hotkey = hotkey
        self._listener = listener
        self._image_processor = image_processor

        if limits is None:
            limits = ExecutorLimits(
                intent_max_seconds=float(config.intent_max_seconds),
                look_max_ms=int(config.look_max_ms),
            )
        reserved = set()
        if getattr(config, "stop_hotkey_enabled", True) and config.stop_hotkey:
            reserved = {config.stop_hotkey.strip().lower()}
        self._executor = Executor(
            registry,
            input_backend,
            profile,
            limits=limits,
            allowed_keys=config.allowed_keys,
            reserved_keys=reserved,
            foreground_check=lambda: self._foreground.check(self._target_hwnd),
            on_event=self._on_executor_event,
        )

        self._cv = threading.Condition(threading.RLock())
        self._worker: threading.Thread | None = None
        self._shutdown = False
        self._started = False

        # ---- state machine ----
        self._state = RunState.IDLE
        self._job_active = False
        self._pause_reason: str | None = None
        self._pause_message = ""
        self._goal = ""
        self._steps = 0
        self._consecutive_errors = 0
        self._consecutive_text_only = 0
        self._last_message = ""
        self._events: deque[dict] = deque()
        self._instructions: list[str] = []
        self._wait_until_active: float | None = None
        self._pending_question: str | None = None
        self._pending_ask_tool: str | None = None
        self._pending_ask_args: dict | None = None
        self._answer: str | None = None
        self._model_busy = False

        # ---- requests from other threads ----
        self._start_requested: str | None = None
        self._cancel_requested = False
        self._pause_requested: str | None = None
        self._resume_requested = False
        self._active_cancel = threading.Event()

        # ---- job-scoped ----
        self._active_base = 0.0
        self._next_turn_at = 0.0
        self._conversation: Conversation | None = None
        self._tool_schemas: list[dict] = []
        self._enabled_tools: set[str] = set()
        self._writer: Any = None
        self._turn_events_snapshot: list[dict] = []
        self._turn_instructions_snapshot: list[str] = []
        # ---- loop guard (unchanged frame + repeated identical action) ----
        self._last_frame_sig: bytes | None = None
        self._same_frame_steps = 0
        self._last_action_key: str | None = None
        self._repeat_streak = 0
        self._snapshot_cache: dict[str, Any] = {
            "state": self._state.value,
            "pause_reason": None,
            "pause_message": "",
            "steps": 0,
            "max_steps": int(self._config.max_steps),
            "active_elapsed": 0.0,
            "model_busy": False,
            "goal": "",
            "pending_question": None,
            "last_message": "",
        }

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        with self._cv:
            if self._started:
                return
            self._started = True
            self._shutdown = False
        self._executor.start()
        self._worker = threading.Thread(target=self._worker_loop, name="gameplayer-orchestrator", daemon=True)
        self._worker.start()

    def shutdown(self) -> None:
        with self._cv:
            self._shutdown = True
            self._active_cancel.set()
            self._executor.abort_all_now()
            self._cv.notify_all()
        worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(3.0)
        self._worker = None
        self._executor.shutdown()
        with self._cv:
            self._executor.set_mode(ExecutorMode.IDLE)
            if self._writer is not None:
                self._close_writer_locked({"status": "shutdown", "steps": self._steps})

    # ------------------------------------------------------------------ public API
    def start_job(self, goal: str) -> bool:
        text = (goal or "").strip()
        with self._cv:
            if self._shutdown or self._state != RunState.IDLE or self._start_requested is not None or self._job_active:
                return False
            if not text:
                return False
            self._start_requested = text
            self._cancel_requested = False
            self._cv.notify_all()
            return True

    def pause(self) -> None:
        with self._cv:
            if self._state != RunState.RUNNING:
                return
            if self._pause_requested is None:
                self._pause_requested = "user"
            self._active_cancel.set()
            self._cv.notify_all()

    def resume(self) -> None:
        with self._cv:
            if self._state == RunState.PAUSED or (self._state == RunState.WAITING_USER and self._answer is not None):
                self._resume_requested = True
                self._cv.notify_all()

    def cancel(self) -> None:
        with self._cv:
            if self._state == RunState.IDLE and self._start_requested is None and not self._job_active:
                return
            self._cancel_requested = True
            self._active_cancel.set()
            self._executor.abort_all_now()
            self._cv.notify_all()

    def send_instruction(self, text: str) -> bool:
        msg = (text or "").strip()
        queued: str | None = None
        with self._cv:
            if self._state in (RunState.RUNNING, RunState.PAUSED) and msg:
                self._instructions.append(msg)
                queued = msg
                self._cv.notify_all()
        if queued is not None:
            self._log({"event": "instruction", "text": queued})
            self._emit("instruction_queued", {"text": queued})
            return True
        return False

    def answer(self, text: str) -> bool:
        msg = (text or "").strip()
        if not msg:
            return False
        with self._cv:
            if self._state != RunState.WAITING_USER:
                return False
            self._answer = msg
            self._resume_requested = True
            self._cv.notify_all()
            return True

    def snapshot(self) -> dict[str, Any]:
        # Never make the Qt GUI thread wait for the orchestrator lock: the
        # worker can hold it while calling into the executor/foreground
        # helpers. If the lock is busy, return the last published snapshot;
        # state changes always call _emit_state() which refreshes the cache.
        if self._cv.acquire(blocking=False):
            try:
                if self._job_active:
                    try:
                        active_elapsed = max(
                            0.0, self._executor.active_time() - self._active_base
                        )
                    except Exception:
                        active_elapsed = 0.0
                else:
                    active_elapsed = 0.0
                snap = {
                    "state": self._state.value,
                    "pause_reason": self._pause_reason,
                    "pause_message": self._pause_message,
                    "steps": self._steps,
                    "max_steps": int(self._config.max_steps),
                    "active_elapsed": active_elapsed,
                    "model_busy": self._model_busy,
                    "goal": self._goal,
                    "pending_question": self._pending_question,
                    "last_message": self._last_message,
                }
                self._snapshot_cache = snap
                return dict(snap)
            finally:
                self._cv.release()
        return dict(self._snapshot_cache)

    def active_intents(self) -> list[ActiveIntentInfo]:
        return self._executor.status()

    def wait_for(self, pred: Callable[[], bool], timeout: float = 3.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if pred():
                    return True
            except Exception:
                pass
            time.sleep(0.01)
        try:
            return bool(pred())
        except Exception:
            return False

    # ------------------------------------------------------------------ helpers
    def _emit(self, name: str, payload: dict) -> None:
        listener = self._listener
        if listener is None:
            return
        try:
            listener(name, payload)
        except Exception as exc:  # pragma: no cover
            print(f"[gameplayer] listener error for '{name}': {exc!r}")

    def _log(self, event: dict) -> None:
        writer = self._writer
        if writer is None:
            return
        try:
            writer.log(event)
        except Exception:
            pass

    def _close_writer_locked(self, summary: dict) -> None:
        writer = self._writer
        self._writer = None
        if writer is None:
            return
        try:
            writer.write_summary(summary)
        except Exception:
            pass
        try:
            writer.close()
        except Exception:
            pass

    def _set_hotkey_active(self, active: bool) -> None:
        hotkey = self._hotkey
        if hotkey is None:
            return
        try:
            hotkey.set_active(bool(active))
        except Exception:
            pass

    def _emit_state(self) -> None:
        self._emit("state", self.snapshot())

    # ------------------------------------------------------------------ worker loop
    def _worker_loop(self) -> None:
        run_turn = False
        while True:
            run_turn = False
            with self._cv:
                if self._shutdown:
                    if self._job_active or self._start_requested is not None:
                        self._cancel_requested = True
                    else:
                        break
                if self._process_control_locked():
                    continue
                if self._shutdown:
                    continue
                if self._state != RunState.RUNNING or self._model_busy:
                    self._cv.wait(0.02)
                    continue
                if self._check_limits_locked():
                    continue
                if self._wait_until_active is not None and self._executor.active_time() < self._wait_until_active:
                    self._cv.wait(0.02)
                    continue
                now = time.monotonic()
                if now < self._next_turn_at:
                    self._cv.wait(min(0.02, max(0.001, self._next_turn_at - now)))
                    continue
                run_turn = True
            if run_turn:
                self._do_turn()

    def _process_control_locked(self) -> bool:
        if self._cancel_requested:
            self._handle_cancel_locked()
            return True
        if self._start_requested is not None and self._state == RunState.IDLE and not self._job_active:
            goal = self._start_requested
            self._start_requested = None
            self._begin_job_locked(goal)
            return True
        if self._resume_requested:
            if self._state == RunState.PAUSED or (self._state == RunState.WAITING_USER and self._answer is not None):
                self._resume_requested = False
                self._handle_resume_locked()
                return True
            if self._state in (RunState.IDLE, RunState.WAITING_USER):
                self._resume_requested = False
        if self._pause_requested is not None and self._state == RunState.RUNNING and not self._model_busy:
            reason = self._pause_requested
            self._pause_requested = None
            self._handle_pause_locked(reason)
            return True
        return False

    def _check_limits_locked(self) -> bool:
        elapsed = self._elapsed_locked()
        limit_time = float(self._config.max_job_minutes) * 60.0
        if elapsed >= limit_time:
            self._finish_job_locked("limit_time", f"ครบเวลาที่ตั้งไว้ {float(self._config.max_job_minutes):g} นาที")
            return True
        if self._steps >= int(self._config.max_steps):
            self._finish_job_locked("limit_steps", f"ครบจำนวนก้าวสูงสุด {int(self._config.max_steps)} ก้าว")
            return True
        return False

    def _elapsed_locked(self) -> float:
        if not self._job_active:
            return 0.0
        try:
            return max(0.0, self._executor.active_time() - self._active_base)
        except Exception:
            return 0.0

    # ------------------------------------------------------------------ transitions
    def _begin_job_locked(self, goal: str) -> None:
        cfg = self._config
        self._goal = goal
        self._steps = 0
        self._consecutive_errors = 0
        self._consecutive_text_only = 0
        self._last_message = ""
        self._events.clear()
        self._instructions.clear()
        self._pause_requested = None
        self._pause_reason = None
        self._pause_message = ""
        self._resume_requested = False
        self._answer = None
        self._pending_question = None
        self._pending_ask_tool = None
        self._pending_ask_args = None
        self._wait_until_active = None
        self._model_busy = False
        self._active_cancel = threading.Event()
        self._turn_events_snapshot = []
        self._turn_instructions_snapshot = []
        self._last_frame_sig = None
        self._same_frame_steps = 0
        self._last_action_key = None
        self._repeat_streak = 0

        system_prompt = build_system_prompt(self._profile, cfg)
        goal_info = profile_prompt_info(self._profile, self._registry)
        self._conversation = Conversation(system_prompt, goal, goal_info)
        self._tool_schemas = build_tool_schemas(
            self._registry, self._profile.packs, wait_max_seconds=float(cfg.wait_max_seconds)
        )
        self._enabled_tools = {s["function"]["name"] for s in self._tool_schemas}

        meta = {
            "goal": goal,
            "profile": self._profile.id,
            "model": cfg.model,
            "hwnd": self._target_hwnd,
            "title": self._target_title,
        }
        try:
            self._writer = self._store.start_run(meta)
        except Exception as exc:
            self._writer = None
            self._emit("banner", {"kind": "warn", "text": f"บันทึกประวัติการเล่นไม่ได้: {exc}"})

        self._active_base = self._executor.active_time()
        self._next_turn_at = 0.0
        self._state = RunState.RUNNING
        self._job_active = True
        self._executor.set_mode(ExecutorMode.RUNNING)
        self._set_hotkey_active(True)
        self._log({"event": "state", "state": "running", "goal": goal})
        self._emit_state()

    def _handle_cancel_locked(self) -> None:
        self._cancel_requested = False
        self._start_requested = None
        self._executor.abort_all_now()
        self._executor.set_mode(ExecutorMode.IDLE)
        self._resume_requested = False
        self._pause_requested = None
        self._active_cancel.set()
        if not self._job_active:
            if self._state != RunState.IDLE:
                self._state = RunState.IDLE
                self._emit_state()
            return
        steps = self._steps
        elapsed = self._elapsed_locked()
        summary = "ยกเลิกโดยผู้ใช้"
        self._job_active = False
        self._state = RunState.IDLE
        self._pause_reason = None
        self._pause_message = ""
        self._answer = None
        self._pending_question = None
        self._pending_ask_tool = None
        self._pending_ask_args = None
        self._wait_until_active = None
        self._instructions.clear()
        self._model_busy = False
        self._log({"event": "finish", "status": "cancelled", "summary": summary, "steps": steps, "elapsed": elapsed})
        self._close_writer_locked({
            "status": "cancelled",
            "summary": summary,
            "steps": steps,
            "elapsed": elapsed,
            "goal": self._goal,
            "profile": self._profile.id,
            "model": self._config.model,
        })
        self._set_hotkey_active(False)
        self._emit("done", {"status": "cancelled", "summary": summary, "steps": steps, "elapsed": elapsed})
        self._emit_state()

    def _handle_resume_locked(self) -> None:
        if not self._foreground.exists(self._target_hwnd):
            self._finish_job_locked("window_closed", "หน้าต่างเกมถูกปิด")
            return
        if not self._foreground.restore(self._target_hwnd):
            self._emit("banner", {"kind": "error", "text": "คืนโฟกัสให้เกมไม่สำเร็จ — กดเล่นต่ออีกครั้ง"})
            return
        if self._state == RunState.WAITING_USER:
            ans = self._answer
            if ans is None:
                return
            tool_name = self._pending_ask_tool or "ask_user"
            result = {"ok": True, "answer": ans}
            if self._conversation is not None:
                self._conversation.add_tool_result(tool_name, result)
            self._log({
                "event": "tool",
                "step": self._steps,
                "name": tool_name,
                "args": {"question": self._pending_question},
                "result": result,
            })
            self._emit("tool", {
                "step": self._steps,
                "name": tool_name,
                "args": {"question": self._pending_question},
                "result": result,
            })
            self._pending_question = None
            self._pending_ask_tool = None
            self._pending_ask_args = None
            self._answer = None
        self._pause_reason = None
        self._pause_message = ""
        self._wait_until_active = None
        self._last_action_key = None
        self._repeat_streak = 0
        self._state = RunState.RUNNING
        self._executor.set_mode(ExecutorMode.RUNNING)
        self._next_turn_at = 0.0
        self._log({"event": "state", "state": "running"})
        self._emit_state()

    def _handle_pause_locked(self, reason: str) -> None:
        if reason in ("user", "focus_lost") and not self._foreground.exists(self._target_hwnd):
            self._finish_job_locked("window_closed", "หน้าต่างเกมถูกปิด")
            return
        self._state = RunState.PAUSED
        self._pause_reason = reason
        if reason not in ("capture_failed", "model_error", "model_idle", "model_loop"):
            self._pause_message = ""
        self._executor.set_mode(ExecutorMode.PAUSED)
        self._log({"event": "state", "state": "paused", "reason": reason, "message": self._pause_message})
        if reason == "focus_lost":
            self._emit("banner", {
                "kind": "warn",
                "text": "เกมไม่มีโฟกัส — กด เล่นต่อ เพื่อคืนโฟกัสให้เกม หรือ ยกเลิก",
            })
        elif reason in ("capture_failed", "model_error", "model_idle", "model_loop") and self._pause_message:
            self._emit("banner", {"kind": "error", "text": self._pause_message})
        self._emit_state()

    def _finish_job_locked(self, status: str, summary: str) -> None:
        steps = self._steps
        elapsed = self._elapsed_locked()
        self._executor.stop_all()
        self._executor.set_mode(ExecutorMode.IDLE)
        self._active_cancel.set()
        self._job_active = False
        self._state = RunState.IDLE
        self._pause_requested = None
        self._pause_reason = None
        self._pause_message = ""
        self._resume_requested = False
        self._answer = None
        self._pending_question = None
        self._pending_ask_tool = None
        self._pending_ask_args = None
        self._instructions.clear()
        self._wait_until_active = None
        self._model_busy = False
        self._log({"event": "finish", "status": status, "summary": summary, "steps": steps, "elapsed": elapsed})
        self._close_writer_locked({
            "status": status,
            "summary": summary,
            "steps": steps,
            "elapsed": elapsed,
            "goal": self._goal,
            "profile": self._profile.id,
            "model": self._config.model,
        })
        self._set_hotkey_active(False)
        self._emit("done", {"status": status, "summary": summary, "steps": steps, "elapsed": elapsed})
        self._emit_state()

    # ------------------------------------------------------------------ executor events
    def _on_executor_event(self, ev: dict) -> None:
        with self._cv:
            self._events.append(ev)
            self._log({"event": "intent_event", **ev})
            if ev.get("type") == "focus_lost":
                if self._state == RunState.RUNNING and not self._cancel_requested:
                    if self._pause_requested is None:
                        self._pause_requested = "focus_lost"
                    self._active_cancel.set()
            self._cv.notify_all()

    # ------------------------------------------------------------------ turns
    def _interrupted(self, cancel_evt: threading.Event) -> bool:
        return bool(
            cancel_evt.is_set()
            or self._cancel_requested
            or self._shutdown
            or self._pause_requested is not None
        )

    def _sleep_interruptible(self, seconds: float, cancel_evt: threading.Event) -> bool:
        """Sleep up to ``seconds``; returns True if interrupted (pause/cancel/shutdown)."""
        deadline = time.monotonic() + seconds
        while True:
            if self._interrupted(cancel_evt):
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(0.02, remaining))

    def _do_turn(self) -> None:
        cfg = self._config
        with self._cv:
            if self._state != RunState.RUNNING or self._pause_requested is not None or self._cancel_requested or self._shutdown:
                return
            self._model_busy = True
            cancel_evt = threading.Event()
            self._active_cancel = cancel_evt
            hwnd = self._target_hwnd
            self._emit_state()
        try:
            self._turn_body(cfg, cancel_evt, hwnd)
        except Exception as exc:  # defensive: a turn bug must not kill the worker
            with self._cv:
                if not self._cancel_requested and not self._shutdown and self._state == RunState.RUNNING:
                    self._consecutive_errors += 1
                    self._log({"event": "error", "message": repr(exc)})
                    self._emit("banner", {"kind": "error", "text": f"เกิดข้อผิดพลาดในรอบทำงาน: {exc}"})
                    if self._consecutive_errors >= 3:
                        self._pause_requested = self._pause_requested or "model_error"
                        self._pause_message = f"เกิดข้อผิดพลาดติดกัน 3 ครั้ง: {exc}"
        finally:
            with self._cv:
                self._model_busy = False
                self._next_turn_at = time.monotonic() + max(0, int(cfg.cycle_min_delay_ms)) / 1000.0
                if self._state == RunState.RUNNING:
                    self._emit_state()
                self._cv.notify_all()

    def _turn_body(self, cfg: AppConfig, cancel_evt: threading.Event, hwnd: int) -> None:
        with self._cv:
            if not self._foreground.exists(hwnd):
                self._finish_job_locked("window_closed", "หน้าต่างเกมถูกปิด")
                return

        # ---- capture (3 attempts) ----
        frame = None
        last_err: Exception | None = None
        for attempt in range(3):
            if self._interrupted(cancel_evt):
                return
            try:
                frame = self._capture.grab()
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                if attempt < 2 and self._sleep_interruptible(0.3, cancel_evt):
                    return
        if frame is None:
            with self._cv:
                if self._interrupted(cancel_evt):
                    return
                self._pause_requested = self._pause_requested or "capture_failed"
                self._pause_message = f"จับภาพหน้าต่างเกมไม่ได้: {last_err}"
            return

        try:
            processed = self._image_processor(
                frame.image, width=int(cfg.image_width), quality=int(cfg.jpeg_quality), grid=bool(cfg.grid_overlay)
            )
        except Exception as exc:
            with self._cv:
                if self._interrupted(cancel_evt):
                    return
                self._consecutive_errors += 1
                self._log({"event": "error", "message": f"image processing failed: {exc!r}"})
                self._emit("banner", {"kind": "error", "text": f"ประมวลผลภาพไม่สำเร็จ: {exc}"})
                if self._consecutive_errors >= 3:
                    self._pause_requested = self._pause_requested or "capture_failed"
                    self._pause_message = "ประมวลผลภาพล้มเหลวติดกัน 3 ครั้ง"
            return
        self._executor.set_client_rect(frame.client_rect)

        # ---- build the turn message under the lock ----
        with self._cv:
            if (
                self._interrupted(cancel_evt)
                or self._state != RunState.RUNNING
                or self._conversation is None
            ):
                return
            step_upcoming = self._steps + 1
            active_elapsed = self._elapsed_locked()
            intents = self._executor.status()
            events_snapshot = list(self._events)
            instructions_snapshot = list(self._instructions)
            frame_sig = _frame_signature(processed.image)
            frame_same = _frames_match(self._last_frame_sig, frame_sig)
            pending_same = self._same_frame_steps + 1 if frame_same else 0
            state_text = format_state_text(
                step=self._steps,
                active_elapsed=active_elapsed,
                goal=self._goal,
                intents=intents,
                events=events_snapshot,
                instructions=instructions_snapshot,
                stalled_steps=pending_same,
            )
            self._conversation.add_user(state_text, processed.jpeg)
            messages = self._conversation.build(
                history_steps=int(cfg.history_steps), image_history=int(cfg.image_history)
            )
            self._turn_events_snapshot = events_snapshot
            self._turn_instructions_snapshot = instructions_snapshot
            self._emit("frame", {"image": processed.image, "step": step_upcoming})

        # ---- model call (no lock held) ----
        t0 = time.monotonic()
        try:
            res = self._client.chat(
                cfg.model,
                messages,
                tools=self._tool_schemas,
                think=bool(cfg.think),
                temperature=float(cfg.temperature),
                num_ctx=int(cfg.num_ctx),
                cancel=cancel_evt,
            )
        except Exception as exc:
            with self._cv:
                if self._conversation is not None:
                    self._conversation.rollback_last_user()
                if self._interrupted(cancel_evt) or self._state != RunState.RUNNING:
                    return
                self._consecutive_errors += 1
                err_text = str(exc) or exc.__class__.__name__
                self._log({"event": "model_error", "message": err_text})
                self._emit("banner", {
                    "kind": "error",
                    "text": f"เชื่อมต่อโมเดลไม่สำเร็จ ({self._consecutive_errors}/3): {err_text}",
                })
                if self._consecutive_errors >= 3:
                    self._pause_requested = "model_error"
                    self._pause_message = f"โมเดลมีปัญหาติดกัน 3 ครั้ง: {err_text}"
                else:
                    self._next_turn_at = time.monotonic() + 1.0
            return

        duration_ms = (time.monotonic() - t0) * 1000.0

        # ---- commit or discard ----
        with self._cv:
            if (
                res.aborted
                or self._interrupted(cancel_evt)
                or self._state != RunState.RUNNING
                or self._conversation is None
            ):
                if self._conversation is not None:
                    self._conversation.rollback_last_user()
                return
            self._steps += 1
            step_no = self._steps
            self._consecutive_errors = 0
            self._last_frame_sig = frame_sig
            self._same_frame_steps = pending_same
            for _ in range(min(len(self._turn_events_snapshot), len(self._events))):
                self._events.popleft()
            for _ in range(min(len(self._turn_instructions_snapshot), len(self._instructions))):
                self._instructions.pop(0)
            self._turn_events_snapshot = []
            self._turn_instructions_snapshot = []
            self._conversation.add_assistant(res.content, res.tool_calls)
            if self._writer is not None:
                try:
                    self._writer.save_frame(step_no, processed.jpeg)
                except Exception:
                    pass
            self._log({
                "event": "frame",
                "step": step_no,
                "assistant": res.content,
                "thinking": res.thinking,
                "tool_calls": res.tool_calls,
                "duration_ms": duration_ms,
                "total_duration_ms": res.total_duration_ms,
                "eval_count": res.eval_count,
            })
            self._emit("model_text", {"step": step_no, "text": res.content, "duration_ms": duration_ms})
            if res.content:
                self._last_message = res.content

            tool_calls = list(res.tool_calls or [])
            if not tool_calls:
                self._consecutive_text_only += 1
                if self._consecutive_text_only >= 3:
                    self._pause_requested = "model_idle"
                    self._pause_message = "โมเดลตอบข้อความเปล่าโดยไม่สั่งการติดกัน 3 รอบ"
                return
            self._consecutive_text_only = 0

            max_actions = max(0, int(cfg.max_actions_per_turn))
            overflow = tool_calls[max_actions:]
            tool_calls = tool_calls[:max_actions]

            ask: tuple[str, str, dict] | None = None
            for tc in tool_calls:
                name = str(tc.get("name") or "")
                args = tc.get("arguments")
                blocked = self._loop_gate_locked(name, args)
                if blocked is not None:
                    self._log({"event": "tool", "step": step_no, "name": name, "args": args, "result": blocked})
                    self._conversation.add_tool_result(name, blocked)
                    self._emit("tool", {"step": step_no, "name": name, "args": args, "result": blocked})
                    if self._pause_requested == "model_loop":
                        break
                    continue
                result, special = self._execute_tool_call(name, args)
                if special is not None:
                    kind, val = special
                    if kind == "finish":
                        finish_result = result if result is not None else {"ok": True}
                        self._log({
                            "event": "tool", "step": step_no, "name": name, "args": args, "result": finish_result,
                        })
                        self._conversation.add_tool_result(name, finish_result)
                        self._emit("tool", {"step": step_no, "name": name, "args": args, "result": finish_result})
                        self._finish_job_locked("finished", str(val))
                        return
                    if kind == "ask":
                        self._log({
                            "event": "ask", "step": step_no, "name": name, "args": args, "question": str(val),
                        })
                        ask = (name, str(val), args if isinstance(args, dict) else {})
                        break
                assert result is not None
                self._log({"event": "tool", "step": step_no, "name": name, "args": args, "result": result})
                self._conversation.add_tool_result(name, result)
                self._emit("tool", {"step": step_no, "name": name, "args": args, "result": result})

            if ask is not None:
                name, question, _args = ask
                self._state = RunState.WAITING_USER
                self._pending_question = question
                self._pending_ask_tool = name
                self._pending_ask_args = _args
                self._answer = None
                self._resume_requested = False
                self._executor.stop_all()
                self._executor.set_mode(ExecutorMode.IDLE)
                self._log({"event": "question", "step": step_no, "text": question})
                self._emit("question", {"text": question})
                self._emit_state()
                return

            # tool calls beyond the per-turn limit are dropped with an error result
            for tc in overflow:
                name = str(tc.get("name") or "")
                result = {
                    "ok": False,
                    "error": f"too many tool calls in one turn (max {max_actions}); ignored",
                }
                self._log({"event": "tool", "step": step_no, "name": name, "args": tc.get("arguments"), "result": result})
                self._conversation.add_tool_result(name, result)
                self._emit("tool", {"step": step_no, "name": name, "args": tc.get("arguments"), "result": result})

    # ------------------------------------------------------------------ loop guard
    def _loop_gate_locked(self, name: str, args: Any) -> dict[str, Any] | None:
        """Reject an identical action repeated while the screenshot is unchanged.

        Returns an error result to send back to the model instead of executing,
        or None when the call may proceed. Also schedules a pause after enough
        consecutive repeats so a stuck model cannot spin forever.
        """
        if name in _NON_ACTION_TOOLS or name not in self._enabled_tools:
            self._last_action_key = None
            self._repeat_streak = 0
            return None
        key = _action_signature(name, args)
        if key == self._last_action_key:
            self._repeat_streak += 1
        else:
            self._last_action_key = key
            self._repeat_streak = 1
        if self._repeat_streak <= REPEAT_ALLOW or self._same_frame_steps < 1:
            return None
        streak = self._repeat_streak
        try:
            args_txt = json.dumps(args, ensure_ascii=False, sort_keys=True, default=str)
        except Exception:
            args_txt = repr(args)
        if len(args_txt) > 120:
            args_txt = args_txt[:117] + "..."
        result: dict[str, Any] = {
            "ok": False,
            "tool": name,
            "error": (
                f"duplicate_action: {name}({args_txt}) was already sent {streak - 1} time(s) in a row "
                "while the screenshot has not changed, so it was NOT executed again. "
                "Try different coordinates or another tool; use wait/ask_user/finish if stuck."
            ),
            "repeat_count": streak,
            "screenshot_unchanged_steps": self._same_frame_steps,
        }
        self._log({
            "event": "loop_guard",
            "tool": name,
            "args": args,
            "repeat": streak,
            "same_frame_steps": self._same_frame_steps,
        })
        if streak == REPEAT_ALLOW + 1:
            self._emit("banner", {
                "kind": "warn",
                "text": (
                    f"ตรวจพบการสั่ง {name} ซ้ำโดยภาพไม่เปลี่ยน — ปฏิเสธการเรียกซ้ำและแจ้งโมเดลให้เปลี่ยนวิธี"
                ),
            })
        if streak >= LOOP_PAUSE_AFTER and self._pause_requested is None:
            self._pause_requested = "model_loop"
            self._pause_message = f"โมเดลสั่ง {name} ซ้ำ {streak} ครั้งโดยภาพไม่เปลี่ยน — หยุดชั่วคราว"
        return result

    # ------------------------------------------------------------------ tool dispatch
    def _execute_tool_call(self, name: str, args: Any) -> tuple[dict | None, tuple[str, str] | None]:
        if isinstance(args, dict) and "__parse_error__" in args:
            return {"ok": False, "error": "invalid arguments JSON"}, None
        if args is None:
            args = {}
        if not isinstance(args, dict):
            return {"ok": False, "error": "arguments must be a JSON object"}, None

        if name == "finish":
            summary = args.get("summary")
            if not isinstance(summary, str) or not summary.strip():
                return {"ok": False, "error": "missing required parameter 'summary'"}, None
            return {"ok": True}, ("finish", summary.strip())

        if name == "ask_user":
            question = args.get("question")
            if not isinstance(question, str) or not question.strip():
                return {"ok": False, "error": "missing required parameter 'question'"}, None
            return None, ("ask", question.strip())

        if name == "stop_all":
            return self._executor.stop_all(), None

        if name == "wait":
            raw = args.get("seconds")
            if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
                return {"ok": False, "error": "parameter 'seconds' must be a number"}, None
            try:
                seconds = float(raw)
            except (TypeError, ValueError):
                return {"ok": False, "error": "parameter 'seconds' must be a number"}, None
            if seconds != seconds or seconds in (float("inf"), float("-inf")):
                return {"ok": False, "error": "parameter 'seconds' must be a finite number"}, None
            seconds = max(1.0, min(float(self._config.wait_max_seconds), seconds))
            self._wait_until_active = self._executor.active_time() + seconds
            return {
                "ok": True,
                "wait_seconds": seconds,
                "note": "active intents keep running during the wait",
            }, None

        if name == "stop":
            channel = args.get("channel")
            if not isinstance(channel, str) or not channel.strip():
                return {"ok": False, "error": "missing required parameter 'channel'"}, None
            return self._executor.stop_intent(channel), None

        if name not in self._enabled_tools or self._registry.get(name) is None:
            return {"ok": False, "error": f"unknown tool '{name}'"}, None
        return self._executor.apply(name, args), None
