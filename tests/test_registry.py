import time

import pytest

from gameplayer.input_backend import DryRunInputBackend
from gameplayer.models import Rect
from gameplayer.profiles import Profile
from gameplayer.skills.packs import build_registry
from gameplayer.skills.registry import (
    Param,
    ParamError,
    SkillContext,
    SkillRegistry,
    TICK,
    validate_params,
)


def _run_gen(gen):
    while True:
        try:
            delay = next(gen)
        except StopIteration:
            return
        time.sleep(max(0.0, min(float(delay or 0.0), 0.05)))


def _ctx(reg, name, args, *, rect=None, bindings=None):
    spec = reg.get(name)
    params = validate_params(spec.params, args)
    backend = DryRunInputBackend()
    profile = Profile(id="t", name="T", bindings=bindings or {})
    ctx = SkillContext(
        input=backend,
        params=params,
        profile=profile,
        clock=time.monotonic,
        rect_provider=lambda: rect,
    )
    return spec.handler(ctx), backend, ctx


def test_validate_params_clamps_and_coerces():
    spec = {
        "speed": Param(type="number", minimum=0.1, maximum=2.0, default=1.0),
        "n": Param(type="integer", minimum=1, maximum=5),
        "flag": Param(type="boolean", default=False),
        "mode": Param(type="string", enum=("a", "b"), required=True),
    }
    out = validate_params(spec, {"speed": "5", "n": 3.0, "mode": "a"})
    assert out == {"speed": 2.0, "n": 3, "flag": False, "mode": "a"}
    assert validate_params(spec, {"n": -4, "mode": "b"})["n"] == 1
    assert validate_params(spec, {"speed": 0.5, "mode": "a"})["speed"] == 0.5


@pytest.mark.parametrize(
    "args, needle",
    [
        ({"n": 1, "bogus": 1, "mode": "a"}, "unknown parameter"),
        ({"n": 1}, "missing required"),
        ({"n": 1, "mode": "z"}, "one of"),
        ({"n": 2.5, "mode": "a"}, "integer"),
        ({"n": 1, "flag": 1, "mode": "a"}, "boolean"),
        ({"n": 1, "speed": "fast", "mode": "a"}, "number"),
        ({"n": True, "mode": "a"}, "integer"),
    ],
)
def test_validate_params_rejects(args, needle):
    spec = {
        "speed": Param(type="number", default=1.0),
        "n": Param(type="integer"),
        "flag": Param(type="boolean", default=False),
        "mode": Param(type="string", enum=("a", "b"), required=True),
    }
    with pytest.raises(ParamError) as err:
        validate_params(spec, args)
    assert needle in str(err.value)


def test_tools_for_packs_filters():
    reg = build_registry()
    generic = {t.name for t in reg.tools_for_packs(["generic"])}
    assert {"move", "look", "attack", "use", "jump", "interact", "select_slot", "press_key", "type_text", "scroll", "click_at"} == generic
    with_mc = {t.name for t in reg.tools_for_packs(["generic", "minecraft"])}
    assert {"mc_sprint_forward", "mc_mine"} <= with_mc
    assert reg.get("stop") is None
    assert reg.get("move").kind == "intent" and reg.get("move").channel == "move"
    assert reg.get("jump").kind == "action"


def test_move_holds_binding_and_releases_after_seconds():
    reg = build_registry()
    gen, backend, _ = _ctx(reg, "move", {"direction": "forward", "seconds": 0.15})
    t0 = time.monotonic()
    _run_gen(gen)
    elapsed = time.monotonic() - t0
    kinds = [(k, v) for _, k, v in backend.timeline]
    assert kinds == [("press", "w"), ("release", "w")]
    assert 0.10 <= elapsed <= 0.45


def test_move_open_ended_runs_until_closed():
    reg = build_registry()
    gen, backend, _ = _ctx(reg, "move", {"direction": "right", "sprint": True})
    assert next(gen) > 0
    assert backend.pressed() == {"d", "ctrl"}
    gen.close()
    assert backend.pressed() == set()


def test_look_sweep_sums_to_dx_and_has_multiple_steps():
    reg = build_registry()
    gen, backend, _ = _ctx(reg, "look", {"dx": 100, "dy": -40, "duration_ms": 120})
    _run_gen(gen)
    rel = [v for _, k, v in backend.timeline if k == "move_rel"]
    assert sum(dx for dx, _ in rel) == 100
    assert sum(dy for _, dy in rel) == -40
    assert len(rel) >= 3


def test_look_zero_duration_sends_once():
    reg = build_registry()
    gen, backend, _ = _ctx(reg, "look", {"dx": 30, "dy": 0, "duration_ms": 0})
    _run_gen(gen)
    rel = [v for _, k, v in backend.timeline if k == "move_rel"]
    assert rel == [(30.0, 0.0)]


def test_jump_taps_for_about_60ms():
    reg = build_registry()
    gen, backend, _ = _ctx(reg, "jump", {})
    t0 = time.monotonic()
    _run_gen(gen)
    elapsed = time.monotonic() - t0
    kinds = [(k, v) for _, k, v in backend.timeline]
    assert kinds == [("press", "space"), ("release", "space")]
    assert 0.04 <= elapsed <= 0.25


def test_click_at_maps_normalized_coords_to_screen_px():
    reg = build_registry()
    gen, backend, _ = _ctx(reg, "click_at", {"x": 500, "y": 500}, rect=Rect(100, 50, 800, 600))
    _run_gen(gen)
    kinds = [(k, v) for _, k, v in backend.timeline]
    assert ("move_abs", (500, 350)) in kinds
    assert ("press", "mouse_left") in kinds and ("release", "mouse_left") in kinds
    assert kinds.index(("move_abs", (500, 350))) < kinds.index(("press", "mouse_left"))


def test_action_helpers_type_scroll_select_slot_press_key():
    reg = build_registry()
    gen, backend, _ = _ctx(reg, "type_text", {"text": "hello"})
    _run_gen(gen)
    assert ("type", "hello") in [(k, v) for _, k, v in backend.timeline]

    gen, backend, _ = _ctx(reg, "scroll", {"amount": 2})
    _run_gen(gen)
    assert ("wheel", 2) in [(k, v) for _, k, v in backend.timeline]

    gen, backend, _ = _ctx(reg, "select_slot", {"n": 3})
    _run_gen(gen)
    assert ("press", "3") in [(k, v) for _, k, v in backend.timeline]

    gen, backend, _ = _ctx(reg, "press_key", {"key": "Tab"})
    _run_gen(gen)
    assert [(k, v) for _, k, v in backend.timeline] == [("press", "tab"), ("release", "tab")]


def test_custom_bindings_are_used():
    reg = build_registry()
    gen, backend, _ = _ctx(reg, "attack", {"seconds": 0.06}, bindings={"attack": "mouse_right"})
    _run_gen(gen)
    assert [(k, v) for _, k, v in backend.timeline] == [("press", "mouse_right"), ("release", "mouse_right")]


def test_minecraft_pack_uses_move_and_attack_channels():
    reg = build_registry()
    mc_move = reg.get("mc_sprint_forward")
    assert mc_move.channel == "move" and mc_move.packs == ("minecraft",)
    gen, backend, _ = _ctx(reg, "mc_sprint_forward", {})
    next(gen)
    assert backend.pressed() == {"w", "ctrl"}
    gen.close()
    assert backend.pressed() == set()
    mc_mine = reg.get("mc_mine")
    assert mc_mine.channel == "attack"
    gen, backend, _ = _ctx(reg, "mc_mine", {"seconds": 0.05})
    _run_gen(gen)
    assert [(k, v) for _, k, v in backend.timeline] == [("press", "mouse_left"), ("release", "mouse_left")]


def test_skill_context_records_held_and_releases():
    backend = DryRunInputBackend()
    ctx = SkillContext(input=backend, params={}, profile=Profile(id="t", name="T"), clock=time.monotonic)
    with ctx.holding("w", "ctrl"):
        assert ctx.held == {"w", "ctrl"}
    assert ctx.held == set() and backend.pressed() == set()
    ctx.press("w")
    assert ctx.held == {"w"}
    ctx.release_held()
    assert backend.pressed() == set()
