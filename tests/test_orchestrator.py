"""Orchestrator tests: turn loop, control tools, pause/resume/cancel, focus, limits."""
from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest

from gameplayer.config import AppConfig
from gameplayer.input_backend import DryRunInputBackend
from gameplayer.ollama import OllamaClient
from gameplayer.orchestrator import Orchestrator
from gameplayer.profiles import Profile
from gameplayer.skills.packs import build_registry
from gameplayer.store import RunStore
from tests.fake_ollama import FakeOllamaServer
from tests.fakes import FakeCapture, FakeForeground, FakeHotkey, wait_until


def tc(name: str, **arguments):
    return {"name": name, "arguments": arguments}


@pytest.fixture
def server():
    s = FakeOllamaServer()
    yield s
    s.close()


@pytest.fixture
def make_orch(tmp_path, server):
    created: list[tuple[Orchestrator, OllamaClient]] = []

    def _make(*, config: AppConfig | None = None, profile: Profile | None = None,
              script: list[dict] | None = None, hwnd: int = 4242,
              capture: FakeCapture | None = None, foreground: FakeForeground | None = None,
              backend: DryRunInputBackend | None = None, hotkey: FakeHotkey | None = None,
              registry=None, limits=None):
        cfg = config or AppConfig(cycle_min_delay_ms=30)
        # Each orchestrator gets a clean script log on the shared fake server.
        with server._lock:
            server.script.clear()
            server._index = 0
            server.requests.clear()
            server.chat_times.clear()
        for entry in script or []:
            server.push(entry)
        backend = backend or DryRunInputBackend()
        capture = capture or FakeCapture()
        fg = foreground or FakeForeground()
        events: list[tuple[str, dict]] = []
        ev_lock = threading.Lock()

        def listener(name, payload):
            with ev_lock:
                events.append((name, payload))

        client = OllamaClient(server.base_url, timeout_s=10.0)
        orch = Orchestrator(
            config=cfg,
            profile=profile or Profile(id="test", name="Test"),
            target_hwnd=hwnd,
            target_title="Test Game",
            capture=capture,
            input_backend=backend,
            client=client,
            registry=registry or build_registry(),
            store=RunStore(tmp_path / "runs", keep=5),
            foreground=fg,
            hotkey=hotkey,
            listener=listener,
            limits=limits,
        )
        orch.start()
        created.append((orch, client))
        return SimpleNamespace(
            orch=orch, backend=backend, capture=capture, fg=fg, events=events,
            ev_lock=ev_lock, server=server, config=cfg, client=client, hotkey=hotkey,
            hwnd=hwnd, store_dir=tmp_path / "runs",
        )

    yield _make
    for orch, client in created:
        try:
            orch.shutdown()
        except Exception:
            pass
        try:
            client.close()
        except Exception:
            pass


def evnames(ns) -> list[str]:
    with ns.ev_lock:
        return [n for n, _ in ns.events]


def evpayloads(ns, name: str) -> list[dict]:
    with ns.ev_lock:
        return [p for n, p in ns.events if n == name]


def tool_results(snapshot_ns, req_index: int) -> list[tuple[str, dict]]:
    msgs = snapshot_ns.server.requests[req_index]["messages"]
    out = []
    for m in msgs:
        if m.get("role") == "tool":
            out.append((m.get("tool_name"), json.loads(m["content"])))
    return out


def test_continuous_intent_keeps_running_while_model_is_slow(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=50),
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward")]},
            {"content": "still walking forward now", "chunk_delay_s": 0.1},
            {"content": "", "tool_calls": [tc("finish", summary="done")]},
        ],
    )
    orch = ns.orch
    assert orch.start_job("walk forward")
    assert wait_until(lambda: "w" in ns.backend.pressed(), 2.0)
    assert wait_until(lambda: len(server.requests) >= 2, 2.0)
    time.sleep(0.12)
    # model is mid-stream on turn 2 and the executor still holds 'w'
    assert len(server.requests) == 2
    assert "w" in ns.backend.pressed()
    assert ("release", "w") not in [(k, v) for _, k, v in ns.backend.timeline]
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 4.0)
    snap = orch.snapshot()
    assert snap["steps"] == 3
    assert "w" not in ns.backend.pressed()
    dones = evpayloads(ns, "done")
    assert dones[-1]["status"] == "finished" and dones[-1]["summary"] == "done"


def test_turn_messages_contain_tool_results_state_text_and_image(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=80),
        script=[
            {"content": "", "tool_calls": [tc("look", dx=100, dy=0, duration_ms=60)]},
            {"content": "", "tool_calls": [tc("finish", summary="ok")]},
        ],
    )
    orch = ns.orch
    assert orch.start_job("look around")
    assert orch.wait_for(lambda: len(evpayloads(ns, "done")) >= 1, 4.0)
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.0)
    assert len(server.requests) == 2
    msgs = server.requests[1]["messages"]
    latest_user = [m for m in msgs if m["role"] == "user"][-1]
    assert "Active intents" in latest_user["content"]
    assert "Events since your last turn" in latest_user["content"]
    assert len(latest_user.get("images") or []) == 1
    tools = tool_results(ns, 1)
    assert any(name == "look" and res.get("ok") is True for name, res in tools)
    assert evpayloads(ns, "done")[-1]["summary"] == "ok"
    assert evpayloads(ns, "done")[-1]["steps"] == 2
    assert len(evpayloads(ns, "frame")) == 2


def test_pause_mid_stream_discards_turn_and_resume_replays_fresh(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=50),
        script=[
            {"content": "thinking about the next move", "chunk_delay_s": 0.1},
            {"content": "", "tool_calls": [tc("finish", summary="ok")]},
        ],
    )
    orch = ns.orch
    assert orch.start_job("pause test")
    assert wait_until(lambda: len(server.requests) >= 1, 2.0)
    time.sleep(0.05)
    orch.pause()
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "paused", 0.4)
    assert orch.snapshot()["steps"] == 0
    time.sleep(0.4)
    assert len(server.requests) == 1
    assert orch.snapshot()["state"] == "paused"
    orch.resume()
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 4.0)
    done = evpayloads(ns, "done")[-1]
    assert done["status"] == "finished"
    assert done["steps"] == 1
    assert ns.hwnd in ns.fg.restore_calls
    # the aborted turn was rolled back: the finish request has only the goal + fresh user message
    msgs = server.requests[1]["messages"]
    assistants = [m for m in msgs if m["role"] == "assistant"]
    assert assistants == []


def test_cancel_mid_stream_releases_keys_immediately(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=50),
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward")]},
            {"content": "thinking slowly about stuff", "chunk_delay_s": 0.1},
        ],
    )
    orch = ns.orch
    assert orch.start_job("cancel test")
    assert wait_until(lambda: "w" in ns.backend.pressed(), 2.0)
    assert wait_until(lambda: len(server.requests) >= 2, 2.0)
    orch.cancel()
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 0.3)
    assert "w" not in ns.backend.pressed()
    assert ("release", "w") in [(k, v) for _, k, v in ns.backend.timeline]
    dones = evpayloads(ns, "done")
    assert dones and dones[-1]["status"] == "cancelled"
    time.sleep(0.5)
    assert len(server.requests) == 2


def test_finish_stops_all_intents_and_emits_done_summary(make_orch, server):
    hotkey = FakeHotkey()
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=50),
        hotkey=hotkey,
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward"), tc("attack")]},
            {"content": "", "tool_calls": [tc("finish", summary="built shelter")]},
        ],
    )
    orch = ns.orch
    assert orch.start_job("build a shelter")
    assert orch.wait_for(lambda: len(evpayloads(ns, "done")) >= 1, 4.0)
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.0)
    done = evpayloads(ns, "done")[-1]
    assert done["status"] == "finished" and done["summary"] == "built shelter"
    assert done["steps"] == 2
    assert ns.backend.pressed() == set()
    latest = RunStore(ns.store_dir, keep=5).latest_dir()
    assert latest is not None
    assert (latest / "summary.json").exists()
    summary = json.loads((latest / "summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "finished" and summary["steps"] == 2
    assert (latest / "frames" / "step_0001.jpg").exists()
    assert (latest / "frames" / "step_0002.jpg").exists()
    assert hotkey.active_history[0] is True
    assert hotkey.active_history[-1] is False


def test_snapshot_does_not_wait_for_busy_orchestrator_lock(make_orch):
    ns = make_orch()
    orch = ns.orch
    # Prime the cached snapshot through the normal (uncontended) path.
    assert orch.snapshot()["state"] == "idle"
    acquired = threading.Event()
    release = threading.Event()

    def hold_lock():
        with orch._cv:
            acquired.set()
            release.wait(1.0)

    holder = threading.Thread(target=hold_lock, daemon=True)
    holder.start()
    try:
        assert acquired.wait(0.5)
        started = time.monotonic()
        snap = orch.snapshot()
        elapsed = time.monotonic() - started
        assert snap["state"] == "idle"
        assert elapsed < 0.1
    finally:
        release.set()
        holder.join(1.0)


def test_ask_user_stops_intents_freezes_clock_then_continues_with_answer(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=50),
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward"), tc("ask_user", question="which way?")]},
            {"content": "", "tool_calls": [tc("finish", summary="went left")]},
        ],
    )
    orch = ns.orch
    assert orch.start_job("explore")
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "waiting_user", 3.0)
    snap = orch.snapshot()
    assert snap["pending_question"] == "which way?"
    assert "w" not in ns.backend.pressed()
    qs = evpayloads(ns, "question")
    assert qs and qs[-1]["text"] == "which way?"
    frozen = snap["active_elapsed"]
    time.sleep(0.35)
    assert orch.snapshot()["active_elapsed"] == pytest.approx(frozen, abs=0.03)
    assert len(server.requests) == 1
    assert orch.answer("left") is True
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 4.0)
    done = evpayloads(ns, "done")[-1]
    assert done["status"] == "finished" and done["summary"] == "went left"
    tools = tool_results(ns, 1)
    ask_results = [res for name, res in tools if name == "ask_user"]
    assert ask_results and ask_results[0].get("answer") == "left"
    assert orch.snapshot()["pending_question"] is None


def test_focus_loss_pauses_keeps_intents_and_resume_represses(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=250),
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward")]},
            {"content": "ok", "tool_calls": [tc("finish", summary="ok")], "chunk_delay_s": 0.1},
        ],
    )
    orch = ns.orch
    assert orch.start_job("focus test")
    assert wait_until(lambda: "w" in ns.backend.pressed(), 2.0)
    ns.fg.focused = False
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "paused", 1.0)
    snap = orch.snapshot()
    assert snap["pause_reason"] == "focus_lost"
    assert "w" not in ns.backend.pressed()
    time.sleep(0.2)
    assert len(server.requests) == 1
    assert [i.channel for i in orch.active_intents()] == ["move"]
    orch.resume()
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "running", 1.0)
    assert wait_until(lambda: "w" in ns.backend.pressed(), 0.5)
    assert sum(1 for _, k, v in ns.backend.timeline if k == "press" and v == "w") >= 2
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 4.0)
    assert evpayloads(ns, "done")[-1]["status"] == "finished"


def test_restore_failure_stays_paused_with_banner(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=250),
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward")]},
            {"content": "ok", "tool_calls": [tc("finish", summary="ok")], "chunk_delay_s": 0.1},
        ],
    )
    orch = ns.orch
    assert orch.start_job("restore test")
    assert wait_until(lambda: "w" in ns.backend.pressed(), 2.0)
    ns.fg.focused = False
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "paused", 1.0)
    ns.fg.restore_ok = False
    orch.resume()
    time.sleep(0.3)
    assert orch.snapshot()["state"] == "paused"
    banners = evpayloads(ns, "banner")
    assert any(b["kind"] == "error" for b in banners)
    assert "w" not in ns.backend.pressed()
    ns.fg.restore_ok = True
    orch.resume()
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "running", 1.0)
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 4.0)
    assert evpayloads(ns, "done")[-1]["status"] == "finished"
    assert ns.fg.restore_calls.count(ns.hwnd) == 2


def test_window_closed_finishes_job_cleanly(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=250),
        script=[{"content": "", "tool_calls": [tc("move", direction="forward")]}],
    )
    orch = ns.orch
    assert orch.start_job("close test")
    assert wait_until(lambda: "w" in ns.backend.pressed(), 2.0)
    ns.fg.exists_ = False
    ns.fg.focused = False
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.5)
    done = evpayloads(ns, "done")[-1]
    assert done["status"] == "window_closed"
    assert ns.backend.pressed() == set()


def test_three_text_only_turns_pause_with_model_idle(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=20),
        script=[
            {"content": "hmm one"},
            {"content": "hmm two"},
            {"content": "hmm three"},
        ],
    )
    orch = ns.orch
    assert orch.start_job("idle test")
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "paused", 3.0)
    snap = orch.snapshot()
    assert snap["pause_reason"] == "model_idle"
    assert snap["steps"] == 3
    assert len(server.requests) == 3


def test_three_model_errors_pause_with_model_error(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=20),
        script=[
            {"status": 500, "error": "boom 1"},
            {"status": 500, "error": "boom 2"},
            {"status": 500, "error": "boom 3"},
        ],
    )
    orch = ns.orch
    assert orch.start_job("error test")
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "paused", 8.0)
    snap = orch.snapshot()
    assert snap["pause_reason"] == "model_error"
    assert snap["steps"] == 0
    assert len(server.requests) == 3
    assert any(b["kind"] == "error" for b in evpayloads(ns, "banner"))
    # resuming with a healthy server works again
    server.push({"content": "", "tool_calls": [tc("finish", summary="recovered")]})
    orch.resume()
    assert orch.wait_for(lambda: len(evpayloads(ns, "done")) >= 1, 4.0)
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.0)
    assert evpayloads(ns, "done")[-1]["status"] == "finished"
    assert evpayloads(ns, "done")[-1]["steps"] == 1


def test_bad_tool_calls_and_overflow_return_errors_not_crash(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=80, max_actions_per_turn=4),
        script=[
            {
                "content": "",
                "tool_calls": [
                    tc("unknown_tool"),
                    tc("press_key", key="win"),
                    tc("jump"),
                    tc("jump"),
                    tc("finish", summary="x"),
                ],
            },
            {
                "content": "",
                "tool_calls": [
                    {"name": "move", "arguments": "{broken"},
                    tc("finish", summary="ok"),
                ],
            },
        ],
    )
    orch = ns.orch
    assert orch.start_job("bad calls")
    assert orch.wait_for(lambda: len(evpayloads(ns, "done")) >= 1, 4.0)
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.0)
    done = evpayloads(ns, "done")[-1]
    # the 5th call (finish) was cut off, so the job kept going to turn 2
    assert done["status"] == "finished" and done["summary"] == "ok"
    assert done["steps"] == 2
    tools1 = tool_results(ns, 1)
    by_name = {}
    for name, res in tools1:
        by_name.setdefault(name, []).append(res)
    assert by_name["unknown_tool"][0]["ok"] is False
    assert "unknown tool" in by_name["unknown_tool"][0]["error"]
    assert by_name["press_key"][0]["ok"] is False
    assert "not allowed" in by_name["press_key"][0]["error"]
    assert all(r["ok"] is True for r in by_name["jump"])
    assert len(by_name["jump"]) == 2
    assert by_name["finish"][0]["ok"] is False
    assert "too many tool calls" in by_name["finish"][0]["error"]
    # second turn: malformed arguments JSON returned as an error tool event
    tool_events = evpayloads(ns, "tool")
    bad_move = [e for e in tool_events if e["name"] == "move"]
    assert bad_move and bad_move[0]["result"]["ok"] is False
    assert "invalid arguments JSON" in bad_move[0]["result"]["error"]
    assert ns.backend.pressed() == set()


def test_limits_max_steps_and_max_time(make_orch, server):
    # (a) max_steps
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=20, max_steps=2),
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward", seconds=0.05)]},
            {"content": "", "tool_calls": [tc("move", direction="backward", seconds=0.05)]},
            {"content": "", "tool_calls": [tc("finish", summary="never")]},
        ],
    )
    orch = ns.orch
    assert orch.start_job("steps limit")
    assert orch.wait_for(lambda: len(evpayloads(ns, "done")) >= 1, 3.0)
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.0)
    done = evpayloads(ns, "done")[-1]
    assert done["status"] == "limit_steps"
    assert done["steps"] == 2
    assert len(server.requests) == 2
    assert ns.backend.pressed() == set()

    # (b) max_job_minutes -> active time limit even while waiting on the wait tool
    ns2 = make_orch(
        config=AppConfig(cycle_min_delay_ms=20, max_job_minutes=0.01),
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward"), tc("wait", seconds=30)]},
        ],
    )
    orch2 = ns2.orch
    assert orch2.start_job("time limit")
    assert orch2.wait_for(lambda: len(evpayloads(ns2, "done")) >= 1, 3.0)
    assert orch2.wait_for(lambda: orch2.snapshot()["state"] == "idle", 1.0)
    done2 = evpayloads(ns2, "done")[-1]
    assert done2["status"] == "limit_time"
    assert "w" not in ns2.backend.pressed()
    assert len(ns2.server.requests) == 1


def test_capture_failure_retries_then_pauses(make_orch, server):
    cap = FakeCapture()
    cap.always_fail = True
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=20),
        capture=cap,
        script=[{"content": "unused"}],
    )
    orch = ns.orch
    assert orch.start_job("capture fail")
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "paused", 3.0)
    snap = orch.snapshot()
    assert snap["pause_reason"] == "capture_failed"
    assert cap.grab_calls == 3
    assert snap["steps"] == 0
    assert any(b["kind"] == "error" for b in evpayloads(ns, "banner"))
    assert ns.server.requests == []


def test_instruction_queued_delivered_next_turn(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=300),
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward")]},
            {"content": "", "tool_calls": [tc("finish", summary="ok")]},
        ],
    )
    orch = ns.orch
    assert orch.start_job("walk")
    assert wait_until(lambda: "w" in ns.backend.pressed(), 2.0)
    assert orch.send_instruction("go left") is True
    assert evpayloads(ns, "instruction_queued")[-1]["text"] == "go left"
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 4.0)
    last_user = [m for m in server.requests[1]["messages"] if m["role"] == "user"][-1]
    assert "User instructions:" in last_user["content"]
    assert "go left" in last_user["content"]
    # instructions are consumed by the turn
    assert evpayloads(ns, "done")[-1]["status"] == "finished"
    snapshot_next = orch.snapshot()
    assert snapshot_next["steps"] == 2


def test_wait_tool_holds_off_next_turn_while_intent_keeps_running(make_orch, server):
    presses_at_turn2: list[set[str]] = []

    def hook(body):
        if len(server.requests) == 2:
            presses_at_turn2.append(ns.backend.pressed())

    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=50),
        script=[
            {"content": "", "tool_calls": [tc("move", direction="forward"), tc("wait", seconds=0.3)]},
            {"content": "", "tool_calls": [tc("finish", summary="ok")]},
        ],
    )
    server.on_chat = hook
    orch = ns.orch
    assert orch.start_job("wait test")
    assert wait_until(lambda: len(server.chat_times) >= 1, 2.0)
    assert wait_until(lambda: "w" in ns.backend.pressed(), 1.0)
    assert wait_until(lambda: len(server.chat_times) >= 2, 3.0)
    delta = server.chat_times[1] - server.chat_times[0]
    # wait(0.3) is clamped up to the schema minimum of 1s
    assert delta >= 0.9
    assert delta < 2.5
    assert presses_at_turn2 and "w" in presses_at_turn2[0]
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 4.0)
    assert evpayloads(ns, "done")[-1]["status"] == "finished"


def test_start_job_refused_while_active_and_empty_goal_rejected(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=250),
        script=[{"content": "", "tool_calls": [tc("finish", summary="ok")]}],
    )
    orch = ns.orch
    assert orch.start_job("   ") is False
    assert orch.start_job("first") is True
    # immediately a second start is refused (either pending start or running)
    assert orch.start_job("second") is False
    assert orch.wait_for(lambda: len(evpayloads(ns, "done")) >= 1, 3.0)
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.0)
    assert evpayloads(ns, "done")[-1]["summary"] == "ok"


def test_cancel_during_waiting_user_ends_job(make_orch, server):
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=30),
        script=[{"content": "", "tool_calls": [tc("ask_user", question="really?")]}],
    )
    orch = ns.orch
    assert orch.start_job("ask then cancel")
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "waiting_user", 3.0)
    orch.cancel()
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.0)
    assert evpayloads(ns, "done")[-1]["status"] == "cancelled"
    time.sleep(0.2)
    assert len(server.requests) == 1


def test_duplicate_click_with_unchanged_frame_is_blocked_and_pauses(make_orch, server):
    same_click = tc("click_at", x=765, y=648, button="left")
    script = [{"content": "", "tool_calls": [same_click]}] * 5
    script.append({"content": "", "tool_calls": [tc("finish", summary="ok")]})
    ns = make_orch(config=AppConfig(cycle_min_delay_ms=100), script=script)
    orch = ns.orch
    assert orch.start_job("win the game")

    assert orch.wait_for(lambda: orch.snapshot()["state"] == "paused", 4.0)
    snap = orch.snapshot()
    assert snap["pause_reason"] == "model_loop"
    assert "ซ้ำ" in snap["pause_message"]
    assert snap["steps"] == 5
    assert len(server.requests) == 5
    # identical action only executed twice; the rest were rejected with feedback
    presses = [ev for ev in ns.backend.timeline if ev[1] == "press" and ev[2] == "mouse_left"]
    assert len(presses) == 2
    # the model saw duplicate_action feedback in the next request
    tool_msgs = [m for m in server.requests[3]["messages"] if m.get("role") == "tool"]
    last = json.loads(tool_msgs[-1]["content"])
    assert last["ok"] is False
    assert "duplicate_action" in last["error"]
    assert last["repeat_count"] == 3 and last["screenshot_unchanged_steps"] == 2
    # state text did warn the model that the screenshot had stopped changing
    user_msgs = [m for m in server.requests[3]["messages"] if m.get("role") == "user"]
    assert "screenshot has not changed" in user_msgs[-1]["content"]
    # logs the loop guard event
    run_dir = ns.store_dir
    log_files = list(run_dir.glob("*/run.jsonl"))
    assert log_files
    assert "loop_guard" in log_files[0].read_text(encoding="utf-8")

    # resuming clears the streak; the model can finish normally
    orch.resume()
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 4.0)
    assert evpayloads(ns, "done")[-1]["status"] == "finished"
    assert orch.snapshot()["steps"] == 6


def test_changing_coordinates_breaks_duplicate_streak(make_orch, server):
    script = [
        {"content": "", "tool_calls": [tc("click_at", x=100, y=100, button="left")]},
        {"content": "", "tool_calls": [tc("click_at", x=100, y=100, button="left")]},
        {"content": "", "tool_calls": [tc("click_at", x=100, y=100, button="left")]},
        {"content": "", "tool_calls": [tc("click_at", x=200, y=150, button="left")]},
        {"content": "", "tool_calls": [tc("finish", summary="ok")]},
    ]
    ns = make_orch(config=AppConfig(cycle_min_delay_ms=100), script=script)
    orch = ns.orch
    assert orch.start_job("try different spots")
    assert orch.wait_for(lambda: len(evpayloads(ns, "done")) >= 1, 5.0)
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.0)
    assert evpayloads(ns, "done")[-1]["status"] == "finished"
    assert orch.snapshot()["steps"] == 5
    msgs = server.requests[4]["messages"]
    click_results = [
        json.loads(m["content"])
        for m in msgs
        if m.get("role") == "tool" and m.get("tool_name") == "click_at"
    ]
    assert len(click_results) == 4
    assert [r.get("ok") for r in click_results] == [True, True, False, True]
    assert "duplicate_action" in click_results[2]["error"]
    presses = [ev for ev in ns.backend.timeline if ev[1] == "press" and ev[2] == "mouse_left"]
    assert len(presses) >= 2


def test_repeated_action_allowed_while_frame_changes(make_orch, server):
    from PIL import ImageDraw

    from gameplayer.models import Frame
    from tests.fakes import FakeCapture, make_frame_image

    class ChangingCapture(FakeCapture):
        def __init__(self):
            super().__init__()
            self._n = 0

        def grab(self):
            with self._lock:
                self.grab_calls += 1
                self._n += 1
                img = make_frame_image()
                draw = ImageDraw.Draw(img)
                color = (250, 40, 40) if self._n % 2 else (40, 40, 250)
                draw.rectangle([0, 0, img.width, img.height // 2], fill=color)
                return Frame(image=img, timestamp=time.time(), client_rect=self.rect, source="fake")

    same_click = tc("click_at", x=300, y=300, button="left")
    script = [{"content": "", "tool_calls": [same_click]}] * 4
    script.append({"content": "", "tool_calls": [tc("finish", summary="ok")]})
    ns = make_orch(
        config=AppConfig(cycle_min_delay_ms=100),
        script=script,
        capture=ChangingCapture(),
    )
    orch = ns.orch
    assert orch.start_job("rapid clicking on animated game")
    assert orch.wait_for(lambda: len(evpayloads(ns, "done")) >= 1, 6.0)
    assert orch.wait_for(lambda: orch.snapshot()["state"] == "idle", 1.0)
    assert evpayloads(ns, "done")[-1]["status"] == "finished"
    # all four identical calls were accepted (none blocked as duplicate_action)
    msgs = server.requests[4]["messages"]
    click_results = [
        json.loads(m["content"])
        for m in msgs
        if m.get("role") == "tool" and m.get("tool_name") == "click_at"
    ]
    assert len(click_results) == 4
    assert all(r.get("ok") is True for r in click_results)
    presses = [ev for ev in ns.backend.timeline if ev[1] == "press" and ev[2] == "mouse_left"]
    assert len(presses) >= 1
