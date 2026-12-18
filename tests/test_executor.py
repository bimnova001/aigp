"""Executor tests: continuous intents, channels, momentary actions, pause/focus."""
from __future__ import annotations

import threading
import time

import pytest

from gameplayer.executor import Executor, ExecutorLimits, ExecutorMode
from gameplayer.input_backend import DryRunInputBackend
from gameplayer.models import Rect
from gameplayer.profiles import Profile
from gameplayer.skills.packs import build_registry
from tests.fakes import wait_until


@pytest.fixture
def make_exec():
    created: list[Executor] = []

    def _make(*, limits: ExecutorLimits | None = None, profile: Profile | None = None,
              registry=None, allowed_keys=None, reserved_keys=(), foreground_check=None):
        reg = registry or build_registry()
        backend = DryRunInputBackend()
        events: list[dict] = []
        ev_lock = threading.Lock()

        def on_event(ev):
            with ev_lock:
                events.append(ev)

        kwargs = dict(
            profile=profile or Profile(id="t", name="T"),
            limits=limits or ExecutorLimits(),
            reserved_keys=reserved_keys,
            foreground_check=foreground_check,
            on_event=on_event,
        )
        if allowed_keys is not None:
            kwargs["allowed_keys"] = allowed_keys
        ex = Executor(reg, backend, **kwargs)
        ex.start()
        ex.set_mode(ExecutorMode.RUNNING)
        created.append(ex)
        return ex, backend, events

    yield _make
    for ex in created:
        ex.shutdown()


def _kinds(backend: DryRunInputBackend) -> list[tuple[str, object]]:
    return [(k, v) for _, k, v in backend.timeline]


def test_move_continues_while_caller_does_nothing(make_exec):
    ex, backend, events = make_exec()
    res = ex.apply("move", {"direction": "forward"})
    assert res["ok"] is True and res["state"] == "active"
    assert wait_until(lambda: "w" in backend.pressed(), 0.5)
    time.sleep(0.25)
    assert "w" in backend.pressed()
    assert not any(e["type"] == "finished" for e in events)
    stop = ex.stop_intent("move")
    assert stop == {"ok": True, "stopped": "move"}
    assert wait_until(lambda: "w" not in backend.pressed(), 0.3)
    assert not any(e["type"] == "finished" for e in events)
    assert ex.stop_intent("move") == {"ok": True, "stopped": None}
    assert ex.stop_intent("nope")["ok"] is False


def test_finite_move_releases_after_seconds_and_emits_finished(make_exec):
    ex, backend, events = make_exec()
    ex.apply("move", {"direction": "forward", "seconds": 0.15})
    assert wait_until(lambda: "w" in backend.pressed(), 0.3)
    assert wait_until(lambda: any(e["type"] == "finished" for e in events), 0.8)
    ev = [e for e in events if e["type"] == "finished"][0]
    assert ev["channel"] == "move" and ev["tool"] == "move"
    assert "w" not in backend.pressed()
    assert _kinds(backend) == [("press", "w"), ("release", "w")]
    assert ex.status() == []


def test_replacing_move_releases_old_key_before_new_press(make_exec):
    ex, backend, _ = make_exec()
    ex.apply("move", {"direction": "forward"})
    assert wait_until(lambda: "w" in backend.pressed(), 0.3)
    res = ex.apply("move", {"direction": "backward"})
    assert res["ok"] is True and res["replaced"] is True
    assert wait_until(lambda: "s" in backend.pressed(), 0.3)
    kinds = _kinds(backend)
    assert kinds.index(("release", "w")) < kinds.index(("press", "s"))
    assert "w" not in backend.pressed()
    # only one move intent exists on the channel
    assert [i.channel for i in ex.status()] == ["move"]
    assert ex.status()[0].args["direction"] == "backward"


def test_layers_combine_move_attack_look(make_exec):
    ex, backend, events = make_exec()
    ex.apply("move", {"direction": "forward"})
    ex.apply("attack", {})
    res = ex.apply("look", {"dx": 120, "dy": 0, "duration_ms": 120})
    assert res["ok"] is True and res["duration_ms"] == 120
    assert wait_until(lambda: any(e["type"] == "finished" and e["channel"] == "look" for e in events), 1.0)
    rel = [v for _, k, v in backend.timeline if k == "move_rel"]
    assert sum(dx for dx, _ in rel) == 120
    assert sum(dy for _, dy in rel) == 0
    assert {"w", "mouse_left"} <= backend.pressed()
    chans = {i.channel for i in ex.status()}
    assert chans == {"move", "attack"}


def test_open_ended_intent_expires_at_cap(make_exec):
    ex, backend, events = make_exec(limits=ExecutorLimits(intent_max_seconds=0.2))
    res = ex.apply("attack", {})
    assert res["until"] == "stopped" and res["cap_seconds"] == 0.2
    assert wait_until(lambda: any(e["type"] == "expired" for e in events), 1.0)
    ev = [e for e in events if e["type"] == "expired"][0]
    assert ev["channel"] == "attack" and ev["tool"] == "attack"
    assert "mouse_left" not in backend.pressed()
    assert ex.status() == []
    assert not any(e["type"] == "finished" for e in events)


def test_momentary_conflict_rejected_and_no_leftover_keys(make_exec):
    ex, backend, _ = make_exec()
    ex.apply("move", {"direction": "forward"})
    assert wait_until(lambda: "w" in backend.pressed(), 0.3)
    res = ex.apply("press_key", {"key": "w"})
    assert res["ok"] is False and "busy" in res["error"]
    res = ex.apply("jump", {})
    assert res["ok"] is True and res["state"] == "queued"
    assert wait_until(lambda: ("release", "space") in _kinds(backend), 0.6)
    assert ("press", "space") in _kinds(backend)
    assert "w" in backend.pressed()


def test_click_at_rejected_while_look_active_and_after_look_ok(make_exec):
    ex, backend, events = make_exec()
    ex.set_client_rect(Rect(100, 50, 800, 600))
    ex.apply("look", {"dx": 100, "dy": 0, "duration_ms": 120})
    res = ex.apply("click_at", {"x": 500, "y": 500})
    assert res["ok"] is False and "look" in res["error"]
    assert wait_until(lambda: any(e["type"] == "finished" and e["channel"] == "look" for e in events), 1.0)
    res = ex.apply("click_at", {"x": 500, "y": 500})
    assert res["ok"] is True and res["state"] == "queued"
    assert wait_until(lambda: ("move_abs", (500, 350)) in _kinds(backend), 0.6)
    assert wait_until(lambda: ("release", "mouse_left") in _kinds(backend), 0.6)
    kinds = _kinds(backend)
    assert kinds.index(("move_abs", (500, 350))) < kinds.index(("press", "mouse_left"))


def test_pause_releases_keys_keeps_intents_and_resume_represses(make_exec):
    ex, backend, events = make_exec()
    ex.apply("move", {"direction": "forward", "seconds": 0.3})
    assert wait_until(lambda: "w" in backend.pressed(), 0.3)
    time.sleep(0.1)
    ex.set_mode(ExecutorMode.PAUSED)
    assert wait_until(lambda: "w" not in backend.pressed(), 0.2)
    assert [i.channel for i in ex.status()] == ["move"]
    frozen = ex.active_time()
    time.sleep(0.35)
    assert ex.active_time() == pytest.approx(frozen, abs=0.02)
    assert not any(e["type"] == "finished" for e in events)
    ex.set_mode(ExecutorMode.RUNNING)
    assert wait_until(lambda: "w" in backend.pressed(), 0.3)
    assert wait_until(lambda: any(e["type"] == "finished" for e in events), 1.0)
    assert "w" not in backend.pressed()
    assert ex.status() == []


def test_focus_lost_releases_all_emits_once_and_blocks_input_until_running_again(make_exec):
    fg = {"ok": True}
    ex, backend, events = make_exec(foreground_check=lambda: fg["ok"])
    ex.apply("move", {"direction": "forward"})
    ex.apply("attack", {})
    assert wait_until(lambda: {"w", "mouse_left"} <= backend.pressed(), 0.4)
    fg["ok"] = False
    assert wait_until(lambda: backend.pressed() == set(), 0.3)
    assert wait_until(lambda: any(e["type"] == "focus_lost" for e in events), 0.3)
    time.sleep(0.15)
    assert sum(1 for e in events if e["type"] == "focus_lost") == 1
    frozen = ex.active_time()
    time.sleep(0.1)
    assert ex.active_time() == pytest.approx(frozen, abs=0.02)
    # foreground returns, but input stays blocked until RUNNING is requested again
    fg["ok"] = True
    time.sleep(0.1)
    assert backend.pressed() == set()
    before = len(backend.timeline)
    ex.set_mode(ExecutorMode.RUNNING)
    assert wait_until(lambda: {"w", "mouse_left"} <= backend.pressed(), 0.3)
    presses = [v for _, k, v in backend.timeline[before:] if k == "press"]
    assert sorted(presses) == ["mouse_left", "w"]


def test_stop_all_and_abort_all_now_release_everything_within_one_tick(make_exec):
    ex, backend, events = make_exec()
    ex.apply("move", {"direction": "forward"})
    ex.apply("attack", {})
    ex.apply("jump", {})
    assert wait_until(lambda: {"w", "mouse_left", "space"} <= backend.pressed(), 0.5)
    t0 = time.monotonic()
    ex.abort_all_now()
    elapsed = time.monotonic() - t0
    assert elapsed < 0.05
    assert backend.pressed() == set()
    assert ex.status() == []
    time.sleep(0.15)
    assert not any(e["type"] in ("finished", "rejected") for e in events)


def test_stop_all_returns_stopped_channels(make_exec):
    ex, backend, _ = make_exec()
    ex.apply("move", {"direction": "forward"})
    ex.apply("use", {})
    assert wait_until(lambda: {"w", "mouse_right"} <= backend.pressed(), 0.3)
    res = ex.stop_all()
    assert res["ok"] is True and set(res["stopped"]) == {"move", "use"}
    assert backend.pressed() == set()
    assert ex.status() == []


def test_generator_exception_becomes_rejected_event_and_releases(make_exec):
    reg = build_registry()

    def boom(ctx):
        ctx.press(ctx.binding("use"))
        while True:
            yield 0.01

    def bad(ctx):
        ctx.press(ctx.binding("use"))
        yield 0.01
        raise RuntimeError("kaboom")

    reg.register_intent("boom", channel="use", description="test", handler=bad)
    ex, backend, events = make_exec(registry=reg)
    res = ex.apply("boom", {})
    assert res["ok"] is True
    assert wait_until(lambda: any(e["type"] == "rejected" for e in events), 0.6)
    ev = [e for e in events if e["type"] == "rejected"][0]
    assert ev["channel"] == "use" and "kaboom" in ev["error"]
    assert backend.pressed() == set()
    assert ex.status() == []


def test_momentary_exception_becomes_rejected_event(make_exec):
    reg = build_registry()

    def bad_action(ctx):
        ctx.press("e")
        yield 0.01
        raise ValueError("action failed")

    reg.register_action("bad_action", description="test", handler=bad_action)
    ex, backend, events = make_exec(registry=reg)
    res = ex.apply("bad_action", {})
    assert res["ok"] is True
    assert wait_until(lambda: any(e["type"] == "rejected" for e in events), 0.6)
    ev = [e for e in events if e["type"] == "rejected"][0]
    assert ev["channel"] is None and "action failed" in ev["error"]
    assert backend.pressed() == set()


def test_press_key_not_allowed_rejected(make_exec):
    ex, backend, _ = make_exec(reserved_keys=("f9",))
    for bad in ("win", "alt", "printscreen", "f9", "nope"):
        res = ex.apply("press_key", {"key": bad})
        assert res["ok"] is False, bad
        assert "not allowed" in res["error"] or "not supported" in res["error"]
    res = ex.apply("press_key", {"key": "E"})
    assert res["ok"] is True
    assert wait_until(lambda: ("press", "e") in _kinds(backend), 0.5)


def test_bad_args_and_unknown_tool_return_errors(make_exec):
    ex, _, _ = make_exec()
    assert ex.apply("nope", {}) == {"ok": False, "error": "unknown tool 'nope'"}
    res = ex.apply("move", {"direction": "sideways"})
    assert res["ok"] is False and "one of" in res["error"]
    res = ex.apply("move", {"direction": "forward", "bogus": 1})
    assert res["ok"] is False and "unknown parameter" in res["error"]
    res = ex.apply("look", {"dx": 100, "dy": 0, "duration_ms": 999999})
    assert res["ok"] is True and res["duration_ms"] == 5000


def test_missing_binding_returns_error(make_exec):
    prof = Profile(id="t", name="T", bindings={})
    ex, _, _ = make_exec(profile=prof)
    # an empty binding is filled from defaults, so remove the key entirely
    prof2 = Profile(id="t2", name="T2")
    prof2.effective_bindings = lambda: {"forward": "", "back": "", "left": "", "right": ""}  # type: ignore
    ex2, _, _ = make_exec(profile=prof2)
    res = ex2.apply("move", {"direction": "forward"})
    assert res["ok"] is False and "binding" in res["error"]


def test_view_queries_do_not_block_while_executor_lock_is_held(make_exec):
    ex, _backend, _events = make_exec()
    ex.apply("move", {"direction": "forward"})
    assert wait_until(lambda: bool(ex.status()), 0.5)

    acquired = threading.Event()
    release = threading.Event()

    def hold_lock():
        with ex._lock:
            acquired.set()
            release.wait(1.0)

    holder = threading.Thread(target=hold_lock, daemon=True)
    holder.start()
    try:
        assert acquired.wait(0.5)
        started = time.monotonic()
        t = ex.active_time()
        status = ex.status()
        elapsed = time.monotonic() - started
        assert t >= 0.0
        assert isinstance(status, list)
        # the GUI tick calls these every 250 ms; they must never wait for the
        # executor lock (which is held while the click guard sleeps)
        assert elapsed < 0.1
    finally:
        release.set()
        holder.join(1.0)
