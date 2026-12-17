"""Minecraft-specific convenience tools (skill pack)."""
from __future__ import annotations

from ..registry import Param, ParamError, SkillContext, SkillRegistry
from ..builtin import _hold


def _seconds_param() -> Param:
    return Param(
        type="number",
        description="How long to keep doing it in seconds (omit to keep going until replaced or stopped)",
        minimum=0.05,
        maximum=10.0,
        required=False,
    )


def _mc_sprint_forward(ctx: SkillContext) -> "object":
    try:
        tokens = [ctx.binding("forward"), ctx.binding("sprint")]
    except ParamError as exc:
        raise ParamError(str(exc)) from None
    return _hold(ctx, tokens, ctx.params.get("seconds"))


def _mc_mine(ctx: SkillContext) -> "object":
    return _hold(ctx, [ctx.binding("attack")], ctx.params.get("seconds"))


def register_minecraft(reg: SkillRegistry) -> None:
    reg.register_intent(
        "mc_sprint_forward",
        channel="move",
        description=(
            "Minecraft helper: hold forward + sprint together. Same as move(direction='forward', "
            "sprint=true) but a single call."
        ),
        handler=_mc_sprint_forward,
        params={"seconds": _seconds_param()},
        packs=("minecraft",),
    )
    reg.register_intent(
        "mc_mine",
        channel="attack",
        description=(
            "Minecraft helper: hold the attack button to mine/break the block under the "
            "crosshair. Same as attack()."
        ),
        handler=_mc_mine,
        params={"seconds": _seconds_param()},
        packs=("minecraft",),
    )
