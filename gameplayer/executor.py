"""Executor: runs continuous intents and momentary actions on a ~60 Hz tick.

The executor is the only component that injects input. It holds one intent per
channel (``move``, ``look``, ``attack``, ``use``), a FIFO of momentary actions,
and an *active clock* that only advances while RUNNING with the target window
focused. Skill generators receive that clock, so pausing or losing focus freezes
all durations automatically.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterable

from .config import ALLOWED_KEYS_DEFAULT
from .input_backend import BaseInputBackend, SCANCODES, normalize_token
from .models import ActiveIntentInfo, Rect
from .profiles import CHANNELS, Profile
from .skills.registry import (
    ParamError,
    SkillContext,
    SkillRegistry,
    TICK,
    validate_params,
)

MOVE_DIRECTION_BINDING = {
    "forward": "forward",
    "backward": "back",
    "left": "left",
    "right": "right",
}


class ExecutorMode(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"


@dataclass
class ExecutorLimits:
    intent_max_seconds: float = 15.0
    look_max_ms: int = 5000
    tick_hz: float = 60.0


@dataclass
class _Intent:
    channel: str
    tool: str
    args: dict[str, Any]
    gen: Any
    ctx: SkillContext
    started_active: float
    cap_deadline: float
    next_tick_at: float


@dataclass
class _Momentary:
    tool: str
    args: dict[str, Any]
    gen: Any
    ctx: SkillContext
    claims: set[str]
    next_tick_at: float


class Executor:
    def __init__(
        self,
        registry: SkillRegistry,
        input_backend: BaseInputBackend,
        profile: Profile,
        *,
        limits: ExecutorLimits | None = None,
        allowed_keys: Iterable[str] | None = None,
        reserved_keys: Iterable[str] = (),
        foreground_check: Callable[[], bool] | None = None,
        on_event: Callable[[dict], None] | None = None,
        clock: Callable[[], float] = time.monotonic,
        tick_hz: float | None = None,
    ) -> None:
        self._registry = registry
        self._input = input_backend
        self._profile = profile
        self._limits = limits or ExecutorLimits()
        self._allowed_keys = (
            {normalize_token(k) for k in allowed_keys}
            if allowed_keys is not None
            else {normalize_token(k) for k in ALLOWED_KEYS_DEFAULT}
        )
        self._reserved_keys = {normalize_token(k) for k in reserved_keys if k}
        self._foreground_check = foreground_check
        self._on_event = on_event
        self._clock = clock
        self._tick_hz = float(tick_hz if tick_hz is not None else self._limits.tick_hz)
        self._tick_period = 1.0 / max(1.0, self._tick_hz)

        self._lock = threading.RLock()
        self._mode = ExecutorMode.IDLE
        self._fg_blocked = False
        self._fg_lost = False
        self._needs_repress = False
        self._active_time = 0.0
        self._last_clock: float | None = None

        self._intents: dict[str, _Intent] = {}
        self._momentary: deque[_Momentary] = deque()
        self._current: _Momentary | None = None
        self._rect: Rect | None = None

        # Lock-free read model for the GUI thread and the orchestrator:
        # (active_time, ((channel, tool, args, started_active, cap_deadline), ...)).
        # It is a single immutable tuple replaced under ``_lock``, so readers
        # never wait for the executor while it sleeps inside the click guard.
        self._view: tuple[
            float, tuple[tuple[str, str, dict[str, Any], float, float], ...]
        ] = (0.0, ())

        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._last_clock = self._clock()
        self._thread = threading.Thread(target=self._run, name="gameplayer-executor", daemon=True)
        self._thread.start()

    def shutdown(self, timeout: float = 1.0) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout)
        self._thread = None
        self.abort_all_now()

    def _run(self) -> None:
        next_at = time.monotonic()
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as exc:  # never let the tick thread die
                print(f"[gameplayer] executor tick error: {exc!r}")
            next_at += self._tick_period
            delay = next_at - time.monotonic()
            if delay < 0:
                next_at = time.monotonic()
                delay = 0.0
            self._stop.wait(delay)

    # ------------------------------------------------------------------ mode / clock
    def _publish_view_locked(self) -> None:
        intents = tuple(
            (ch, it.tool, dict(it.args), it.started_active, it.cap_deadline)
            for ch in CHANNELS
            if (it := self._intents.get(ch)) is not None
        )
        self._view = (self._active_time, intents)

    def set_mode(self, mode: ExecutorMode) -> None:
        mode = ExecutorMode(mode)
        with self._lock:
            prev = self._mode
            self._mode = mode
            if mode == ExecutorMode.RUNNING:
                self._fg_blocked = False
                self._needs_repress = True
            else:
                if prev == ExecutorMode.RUNNING or self._input.pressed():
                    self._input.release_all()
                self._needs_repress = False
            self._publish_view_locked()

    def set_client_rect(self, rect: Rect | None) -> None:
        with self._lock:
            self._rect = rect

    def active_time(self) -> float:
        # Lock-free: the GUI tick and the orchestrator query this frequently
        # while the executor may be holding its lock inside the click guard.
        # A float attribute store is atomic in CPython, and keeping this
        # current (not one tick behind) is important for skill generators.
        return self._active_time

    def _get_rect(self) -> Rect | None:
        with self._lock:
            return self._rect

    def status(self) -> list[ActiveIntentInfo]:
        now, entries = self._view
        out: list[ActiveIntentInfo] = []
        for ch, tool, args, started_active, cap_deadline in entries:
            out.append(
                ActiveIntentInfo(
                    channel=ch,
                    tool=tool,
                    args=dict(args),
                    age_s=max(0.0, now - started_active),
                    cap_remaining_s=max(0.0, cap_deadline - now),
                )
            )
        return out

    # ------------------------------------------------------------------ apply
    def _error(self, msg: str) -> dict:
        return {"ok": False, "error": msg}

    def _resolve_binding(self, name: str) -> str | None:
        try:
            bindings = self._profile.effective_bindings()
        except Exception:
            return None
        value = bindings.get(name)
        if not value or not str(value).strip():
            return None
        return normalize_token(value)

    def apply(self, tool: str, args: dict) -> dict:
        spec = self._registry.get(tool)
        if spec is None:
            return self._error(f"unknown tool '{tool}'")
        if args is None:
            args = {}
        if not isinstance(args, dict):
            return self._error("arguments must be a JSON object")

        try:
            params = validate_params(spec.params, args)
        except ParamError as exc:
            return self._error(str(exc))

        # ---- extra validation per tool -----------------------------------
        if tool == "look":
            params["duration_ms"] = int(min(params["duration_ms"], self._limits.look_max_ms))
        elif tool == "press_key":
            key = normalize_token(params["key"])
            if key not in self._allowed_keys or key in self._reserved_keys or key not in SCANCODES:
                return self._error(f"key '{key}' is not allowed")
            params["key"] = key
        elif tool == "type_text":
            text = params["text"]
            if not (1 <= len(text) <= 200):
                return self._error("parameter 'text' must be 1-200 characters")
        elif spec.kind == "intent":
            err = self._check_intent_bindings(tool, params)
            if err:
                return self._error(err)

        with self._lock:
            if spec.kind == "intent":
                result = self._apply_intent(spec, tool, params)
            else:
                result = self._apply_action(spec, tool, params)
            self._publish_view_locked()
            return result

    def _check_intent_bindings(self, tool: str, params: dict) -> str | None:
        needed: list[str] = []
        if tool == "move":
            needed.append(MOVE_DIRECTION_BINDING[params["direction"]])
            if params.get("sprint"):
                needed.append("sprint")
        elif tool == "attack":
            needed.append("attack")
        elif tool == "use":
            needed.append("use")
        elif tool == "mc_sprint_forward":
            needed.extend(["forward", "sprint"])
        elif tool == "mc_mine":
            needed.append("attack")
        for name in needed:
            if self._resolve_binding(name) is None:
                return f"no key binding for '{name}' in profile '{self._profile.id}'"
        return None

    def _apply_intent(self, spec, tool: str, params: dict) -> dict:
        ch = spec.channel
        assert ch is not None
        old = self._intents.pop(ch, None)
        if old is not None:
            self._close_generator(old.gen, old.ctx)

        ctx = SkillContext(
            input=self._input,
            params=params,
            profile=self._profile,
            clock=self.active_time,
            rect_provider=self._get_rect,
        )
        try:
            gen = spec.handler(ctx)
        except Exception as exc:
            return self._error(f"tool '{tool}' failed to start: {exc}")

        now = self._active_time
        intent = _Intent(
            channel=ch,
            tool=tool,
            args=dict(params),
            gen=gen,
            ctx=ctx,
            started_active=now,
            cap_deadline=now + self._limits.intent_max_seconds,
            next_tick_at=now,
        )
        self._intents[ch] = intent

        if tool == "look":
            until = f"{params['duration_ms'] / 1000.0:.1f}s"
        elif params.get("seconds") is not None:
            until = f"{float(params['seconds']):.1f}s"
        else:
            until = "stopped"
        result: dict[str, Any] = {
            "ok": True,
            "tool": tool,
            "channel": ch,
            "state": "active",
            "replaced": old is not None,
            "until": until,
            "cap_seconds": self._limits.intent_max_seconds,
        }
        if tool == "look":
            result["duration_ms"] = params["duration_ms"]
        return result

    def _claims_for(self, tool: str, params: dict) -> tuple[set[str], str | None]:
        claims: set[str] = set()
        if tool == "jump":
            b = self._resolve_binding("jump")
            if b is None:
                return claims, "no key binding for 'jump'"
            claims.add(b)
        elif tool == "interact":
            b = self._resolve_binding("interact")
            if b is None:
                return claims, "no key binding for 'interact'"
            claims.add(b)
        elif tool == "select_slot":
            claims.add(str(params["n"]))
        elif tool == "press_key":
            claims.add(params["key"])
        elif tool == "click_at":
            claims.add(f"mouse_{params.get('button', 'left')}")
        return claims, None

    def _apply_action(self, spec, tool: str, params: dict) -> dict:
        if tool == "click_at" and "look" in self._intents:
            return self._error("a look is in progress; wait until it finishes before click_at")
        claims, err = self._claims_for(tool, params)
        if err:
            return self._error(err)

        busy: set[str] = set()
        for it in self._intents.values():
            busy |= set(it.ctx.held)
        if self._current is not None:
            busy |= set(self._current.ctx.held) | set(self._current.claims)
        conflict = sorted(claims & busy)
        if conflict:
            return self._error(f"key '{conflict[0]}' is busy (held by an active intent); stop it first")

        ctx = SkillContext(
            input=self._input,
            params=params,
            profile=self._profile,
            clock=self.active_time,
            rect_provider=self._get_rect,
        )
        try:
            gen = spec.handler(ctx)
        except Exception as exc:
            return self._error(f"tool '{tool}' failed to start: {exc}")
        self._momentary.append(
            _Momentary(
                tool=tool,
                args=dict(params),
                gen=gen,
                ctx=ctx,
                claims=claims,
                next_tick_at=self._active_time,
            )
        )
        return {"ok": True, "tool": tool, "state": "queued"}

    # ------------------------------------------------------------------ stop / abort
    @staticmethod
    def _close_generator(gen: Any, ctx: SkillContext) -> None:
        try:
            gen.close()
        except Exception:
            pass
        try:
            ctx.release_held()
        except Exception:
            pass

    def stop_intent(self, channel: str) -> dict:
        ch = str(channel).strip().lower() if channel is not None else ""
        if ch not in CHANNELS:
            return self._error(f"unknown channel '{channel}'")
        with self._lock:
            it = self._intents.pop(ch, None)
            if it is None:
                self._publish_view_locked()
                return {"ok": True, "stopped": None}
            self._close_generator(it.gen, it.ctx)
            self._publish_view_locked()
            return {"ok": True, "stopped": ch}

    def stop_all(self) -> dict:
        with self._lock:
            stopped: list[str] = []
            for ch in CHANNELS:
                it = self._intents.pop(ch, None)
                if it is not None:
                    self._close_generator(it.gen, it.ctx)
                    stopped.append(ch)
            for m in list(self._momentary):
                self._close_generator(m.gen, m.ctx)
            self._momentary.clear()
            if self._current is not None:
                self._close_generator(self._current.gen, self._current.ctx)
                self._current = None
            self._input.release_all()
            self._publish_view_locked()
            return {"ok": True, "stopped": stopped}

    def abort_all_now(self) -> None:
        with self._lock:
            for ch in CHANNELS:
                it = self._intents.pop(ch, None)
                if it is not None:
                    self._close_generator(it.gen, it.ctx)
            for m in list(self._momentary):
                self._close_generator(m.gen, m.ctx)
            self._momentary.clear()
            if self._current is not None:
                self._close_generator(self._current.gen, self._current.ctx)
                self._current = None
            self._input.release_all()
            self._publish_view_locked()

    # ------------------------------------------------------------------ tick
    def _tick(self) -> None:
        events: list[dict] = []
        with self._lock:
            now = self._clock()
            if self._last_clock is None:
                self._last_clock = now
            dt = now - self._last_clock
            self._last_clock = now
            if dt < 0:
                dt = 0.0
            dt = min(dt, 0.5)

            if self._mode != ExecutorMode.RUNNING:
                self._fg_lost = False
                return

            fg_ok = True if self._foreground_check is None else bool(self._foreground_check())
            if not fg_ok:
                if not self._fg_lost:
                    self._fg_lost = True
                    self._fg_blocked = True
                    self._needs_repress = False
                    self._input.release_all()
                    events.append({"type": "focus_lost"})
                return_early = True
            else:
                return_early = False

            if not return_early:
                if self._fg_blocked:
                    return_early = True
                else:
                    # running, focused, not blocked
                    self._fg_lost = False
                    self._active_time += dt
                    if self._needs_repress:
                        self._needs_repress = False
                        for ch in CHANNELS:
                            it = self._intents.get(ch)
                            if it is not None:
                                for token in sorted(it.ctx.held):
                                    self._input.press(token)
                        if self._current is not None:
                            for token in sorted(self._current.ctx.held):
                                self._input.press(token)
                    self._step(events)
                    self._publish_view_locked()
        if events:
            self._emit_all(events)

    def _step(self, events: list[dict]) -> None:
        now_act = self._active_time

        # ---- intents -----------------------------------------------------
        for ch in CHANNELS:
            it = self._intents.get(ch)
            if it is None:
                continue
            if now_act >= it.cap_deadline:
                self._close_generator(it.gen, it.ctx)
                self._intents.pop(ch, None)
                events.append({
                    "type": "expired",
                    "channel": ch,
                    "tool": it.tool,
                    "args": dict(it.args),
                    "elapsed_s": max(0.0, now_act - it.started_active),
                })
                continue
            steps = 0
            while it.next_tick_at <= now_act and steps < 4 and self._intents.get(ch) is it:
                steps += 1
                try:
                    delay = next(it.gen)
                except StopIteration:
                    it.ctx.release_held()
                    self._intents.pop(ch, None)
                    events.append({
                        "type": "finished",
                        "channel": ch,
                        "tool": it.tool,
                        "args": dict(it.args),
                        "elapsed_s": max(0.0, now_act - it.started_active),
                    })
                    break
                except Exception as exc:
                    it.ctx.release_held()
                    self._intents.pop(ch, None)
                    events.append({
                        "type": "rejected",
                        "channel": ch,
                        "tool": it.tool,
                        "args": dict(it.args),
                        "error": str(exc),
                    })
                    break
                delay_s = float(delay) if delay is not None else 0.0
                if delay_s <= 0:
                    delay_s = 1e-3
                it.next_tick_at = now_act + delay_s

        # ---- momentary actions ------------------------------------------
        if self._current is None and self._momentary:
            self._current = self._momentary.popleft()
        m = self._current
        if m is not None:
            steps = 0
            while m.next_tick_at <= now_act and steps < 4 and self._current is m:
                steps += 1
                try:
                    delay = next(m.gen)
                except StopIteration:
                    m.ctx.release_held()
                    self._current = None
                    break
                except Exception as exc:
                    m.ctx.release_held()
                    self._current = None
                    events.append({
                        "type": "rejected",
                        "channel": None,
                        "tool": m.tool,
                        "args": dict(m.args),
                        "error": str(exc),
                    })
                    break
                delay_s = float(delay) if delay is not None else 0.0
                if delay_s <= 0:
                    delay_s = 1e-3
                m.next_tick_at = now_act + delay_s

    def _emit_all(self, events: list[dict]) -> None:
        if not self._on_event:
            return
        for ev in events:
            try:
                self._on_event(ev)
            except Exception as exc:  # pragma: no cover - listener bugs must not kill us
                print(f"[gameplayer] executor event listener error: {exc!r}")
