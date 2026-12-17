"""Built-in generic tools: continuous intents and momentary actions.

Every tool handler is a generator. It yields the number of seconds until the
next step; the executor drives it on its own thread and closes it (releasing
held tokens) when the intent is replaced, stopped, paused or expired.
"""
from __future__ import annotations

from typing import Any, Iterator

from .registry import Param, ParamError, SkillContext, SkillRegistry, TICK

MOVE_DIRECTIONS = {
    "forward": "forward",
    "backward": "back",
    "left": "left",
    "right": "right",
}

SECONDS_ARGS = dict(
    description="How long to keep doing it in seconds (omit to keep going until replaced or stopped)",
    minimum=0.05,
    maximum=10.0,
    required=False,
)


def _hold(ctx: SkillContext, tokens: list[str], seconds: float | None) -> Iterator[float]:
    """Press tokens, hold for ``seconds`` (or forever), always release on exit."""
    start = ctx.now()
    with ctx.holding(*tokens):
        if seconds is None:
            while True:
                yield TICK
        else:
            while True:
                elapsed = ctx.now() - start
                if elapsed >= seconds:
                    break
                yield min(TICK, max(1e-3, seconds - elapsed))


def _direction_tokens(ctx: SkillContext) -> list[str]:
    direction = ctx.params["direction"]
    binding_name = MOVE_DIRECTIONS[direction]
    tokens = [ctx.binding(binding_name)]
    if ctx.params.get("sprint"):
        tokens.append(ctx.binding("sprint"))
    return tokens


def _move(ctx: SkillContext) -> Iterator[float]:
    return _hold(ctx, _direction_tokens(ctx), ctx.params.get("seconds"))


def _attack(ctx: SkillContext) -> Iterator[float]:
    return _hold(ctx, [ctx.binding("attack")], ctx.params.get("seconds"))


def _use(ctx: SkillContext) -> Iterator[float]:
    return _hold(ctx, [ctx.binding("use")], ctx.params.get("seconds"))


def _look(ctx: SkillContext) -> Iterator[float]:
    dx = float(ctx.params["dx"])
    dy = float(ctx.params["dy"])
    duration_ms = int(ctx.params["duration_ms"])
    if duration_ms <= 0:
        ctx.input.move_rel(dx, dy)
        return
    total = duration_ms / 1000.0
    start = ctx.now()
    sent_x = 0.0
    sent_y = 0.0
    while True:
        elapsed = ctx.now() - start
        t = 1.0 if total <= 0 else min(1.0, max(0.0, elapsed / total))
        tx = float(round(dx * t))
        ty = float(round(dy * t))
        if tx != sent_x or ty != sent_y:
            ctx.input.move_rel(tx - sent_x, ty - sent_y)
            sent_x, sent_y = tx, ty
        if t >= 1.0:
            break
        yield min(TICK, max(1e-3, total - elapsed))


def _tap(ctx: SkillContext, token: str) -> Iterator[float]:
    with ctx.holding(token):
        yield 0.06


def _jump(ctx: SkillContext) -> Iterator[float]:
    return _tap(ctx, ctx.binding("jump"))


def _interact(ctx: SkillContext) -> Iterator[float]:
    return _tap(ctx, ctx.binding("interact"))


def _select_slot(ctx: SkillContext) -> Iterator[float]:
    return _tap(ctx, str(ctx.params["n"]))


def _press_key(ctx: SkillContext) -> Iterator[float]:
    return _tap(ctx, str(ctx.params["key"]).strip().lower())


def _type_text(ctx: SkillContext) -> Iterator[float]:
    text = ctx.params["text"]
    if not isinstance(text, str) or not (1 <= len(text) <= 200):
        raise ParamError("parameter 'text' must be 1-200 characters")
    ctx.input.type_text(text)
    if False:  # pragma: no cover - keeps this a generator function
        yield 0.0


def _scroll(ctx: SkillContext) -> Iterator[float]:
    ctx.input.wheel(int(ctx.params["amount"]))
    if False:  # pragma: no cover - keeps this a generator function
        yield 0.0


def _click_at(ctx: SkillContext) -> Iterator[float]:
    rect = ctx.rect()
    if rect is None:
        raise ParamError("client rectangle is not available yet")
    x = float(ctx.params["x"])
    y = float(ctx.params["y"])
    px = rect.x + x / 1000.0 * rect.width
    py = rect.y + y / 1000.0 * rect.height
    ctx.input.move_abs(int(px), int(py))
    yield 0.03
    button = ctx.params.get("button", "left")
    with ctx.holding(f"mouse_{button}"):
        yield 0.05


def register_builtin(reg: SkillRegistry) -> None:
    generic = ("generic",)

    reg.register_intent(
        "move",
        channel="move",
        description=(
            "Hold a movement direction continuously until it is replaced, stopped or expires. "
            "The key stays pressed while you think, so you do not need to call move again on "
            "every turn. Omit 'seconds' for open-ended movement."
        ),
        handler=_move,
        params={
            "direction": Param(
                type="string",
                description="forward, backward, left or right",
                enum=("forward", "backward", "left", "right"),
                required=True,
            ),
            "sprint": Param(type="boolean", description="Also hold the sprint key", default=False),
            "seconds": Param(type="number", **SECONDS_ARGS),
        },
        packs=generic,
    )

    reg.register_intent(
        "look",
        channel="look",
        description=(
            "Turn the camera by a relative mouse movement over duration_ms milliseconds. "
            "dx and dy are pixels on the game's own resolution: positive dx turns right, "
            "positive dy turns down. Negative dx turns left, negative dy turns up. "
            "Aim in a straight line from the current view."
        ),
        handler=_look,
        params={
            "dx": Param(type="number", description="Horizontal mouse pixels (+ right, - left)", minimum=-8000, maximum=8000, required=True),
            "dy": Param(type="number", description="Vertical mouse pixels (+ down, - up)", minimum=-8000, maximum=8000, required=True),
            "duration_ms": Param(type="integer", description="Spread the movement over this many milliseconds", default=200, minimum=0, maximum=5000),
        },
        packs=generic,
    )

    reg.register_intent(
        "attack",
        channel="attack",
        description=(
            "Hold the attack button continuously (left mouse by default). While held the game "
            "keeps attacking/mining. Omit 'seconds' to keep holding until replaced or stopped."
        ),
        handler=_attack,
        params={"seconds": Param(type="number", **SECONDS_ARGS)},
        packs=generic,
    )

    reg.register_intent(
        "use",
        channel="use",
        description=(
            "Hold the use button continuously (right mouse by default). Omit 'seconds' to keep "
            "holding until replaced or stopped."
        ),
        handler=_use,
        params={"seconds": Param(type="number", **SECONDS_ARGS)},
        packs=generic,
    )

    reg.register_action(
        "jump",
        description="Press and release the jump key once (a short hop).",
        handler=_jump,
        packs=generic,
    )
    reg.register_action(
        "interact",
        description="Press and release the interact key once (e.g. open/use/enter).",
        handler=_interact,
        packs=generic,
    )
    reg.register_action(
        "select_slot",
        description="Press a hotbar slot number key once (e.g. 1-9 in Minecraft).",
        handler=_select_slot,
        params={"n": Param(type="integer", description="Slot number (1-9)", minimum=1, maximum=9, required=True)},
        packs=generic,
    )
    reg.register_action(
        "press_key",
        description="Tap one keyboard key briefly. Only allowed keys may be used.",
        handler=_press_key,
        params={"key": Param(type="string", description="Key name such as e, tab, enter, esc, w", required=True)},
        packs=generic,
    )
    reg.register_action(
        "type_text",
        description="Type a short piece of text (1-200 characters) into the focused window.",
        handler=_type_text,
        params={"text": Param(type="string", description="Text to type", required=True)},
        packs=generic,
    )
    reg.register_action(
        "scroll",
        description="Turn the mouse wheel by a number of notches (negative scrolls down).",
        handler=_scroll,
        params={"amount": Param(type="integer", description="Notches (+ up, - down)", minimum=-10, maximum=10, required=True)},
        packs=generic,
    )
    reg.register_action(
        "click_at",
        description=(
            "Move the cursor to a normalized point of the game view and click. x and y are in "
            "the 0-1000 scale shown on the grid overlay (0,0 is top-left, 1000,1000 is "
            "bottom-right). Rejected while a look is in progress."
        ),
        handler=_click_at,
        params={
            "x": Param(type="number", description="Horizontal position 0-1000", minimum=0, maximum=1000, required=True),
            "y": Param(type="number", description="Vertical position 0-1000", minimum=0, maximum=1000, required=True),
            "button": Param(type="string", description="left, right or middle", default="left", enum=("left", "right", "middle")),
        },
        packs=generic,
    )

