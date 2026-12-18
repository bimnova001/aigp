"""Prompt construction: tool schemas, system prompt, per-turn state text and
the rolling conversation history sent to the VLM."""
from __future__ import annotations

import base64
import json
from typing import Any, Iterable

from .config import AppConfig
from .models import ActiveIntentInfo
from .profiles import BINDING_NAMES, CHANNELS, Profile
from .skills.registry import Param, SkillRegistry, ToolSpec


# ---------------------------------------------------------------------- schemas
def _param_schema(p: Param) -> dict[str, Any]:
    s: dict[str, Any] = {"type": p.type}
    if p.description:
        s["description"] = p.description
    if p.enum is not None:
        s["enum"] = list(p.enum)
    if p.minimum is not None:
        s["minimum"] = p.minimum
    if p.maximum is not None:
        s["maximum"] = p.maximum
    if p.default is not None:
        s["default"] = p.default
    return s


def tool_schema_for(spec: ToolSpec) -> dict[str, Any]:
    props = {name: _param_schema(p) for name, p in spec.params.items()}
    required = [name for name, p in spec.params.items() if p.required]
    parameters: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        parameters["required"] = required
    return {
        "type": "function",
        "function": {
            "name": spec.name,
            "description": spec.description,
            "parameters": parameters,
        },
    }


def _fn(name: str, description: str, props: dict[str, dict[str, Any]], required: list[str] | None = None) -> dict[str, Any]:
    params: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        params["required"] = required
    return {"type": "function", "function": {"name": name, "description": description, "parameters": params}}


def control_tool_schemas(wait_max_seconds: float = 30.0) -> list[dict[str, Any]]:
    return [
        _fn(
            "finish",
            "Call when the goal is achieved or cannot be achieved. Stops all intents, releases all keys and ends the job.",
            {"summary": {"type": "string", "description": "Short summary of the result, in the user's language."}},
            ["summary"],
        ),
        _fn(
            "ask_user",
            "Ask the human a question when you are stuck, unsure or need a decision. Stops all intents and waits for the answer.",
            {"question": {"type": "string", "description": "A clear question for the user, in the user's language."}},
            ["question"],
        ),
        _fn(
            "stop_all",
            "Stop every running intent and release all held keys immediately.",
            {},
        ),
        _fn(
            "wait",
            "Wait for a while without deciding anything new; active intents keep running during the wait (use it to let a 'seconds' action finish).",
            {
                "seconds": {
                    "type": "number",
                    "description": "How many seconds to wait (1 to the configured maximum).",
                    "minimum": 1,
                    "maximum": float(wait_max_seconds),
                }
            },
            ["seconds"],
        ),
    ]


def build_tool_schemas(
    registry: SkillRegistry,
    packs: Iterable[str],
    *,
    wait_max_seconds: float = 30.0,
) -> list[dict[str, Any]]:
    schemas: list[dict[str, Any]] = []
    schemas.extend(control_tool_schemas(wait_max_seconds))
    schemas.append(
        _fn(
            "stop",
            "Stop the intent running on one channel (releases its keys). The other channels keep running.",
            {
                "channel": {
                    "type": "string",
                    "description": "Which channel to stop.",
                    "enum": list(CHANNELS),
                }
            },
            ["channel"],
        )
    )
    for spec in registry.tools_for_packs(packs):
        schemas.append(tool_schema_for(spec))
    return schemas


# ---------------------------------------------------------------------- prompt
def build_system_prompt(profile: Profile, config: AppConfig) -> str:
    cap = float(config.intent_max_seconds)
    lines = [
        "You are the supervisor of an automated game player. Each turn you see a screenshot of the game window "
        "and decide what the character should do next. You act only by calling the provided tools; a separate "
        "executor carries out your commands at about 60 Hz, between and during your turns.",
        "",
        "CONTINUOUS INTENTS (move, look, attack, use):",
        "- An intent keeps running automatically, at full speed, while you are thinking: it continues until you replace or stop "
        "it, or its safety cap is reached. So call an intent once and do not repeat the same call every turn just "
        "to keep it going; it is already still running unless an event says it finished, expired or was rejected.",
        "- There is one intent per channel: move (direction), look (camera sweep), attack (hold attack button), "
        "use (hold use button). Calling a tool on the same channel replaces the old intent (old keys are released first).",
        "- To stop moving/attacking, call stop(channel=...) or stop_all(). You do not need to stop an intent before "
        "calling another tool on a different channel; intents on different channels combine (e.g. move + attack + look).",
        f"- Open-ended intents are auto-stopped after at most {cap:g} seconds. When 'events' says an intent expired, "
        "decide whether to start it again.",
        "- Seconds/duration_ms count only while the game window is focused and the job is running; pausing freezes them.",
        "",
        "TOOLS:",
        "- look(dx, dy, duration_ms): relative mouse movement in the game's own pixels. dx > 0 turns right, dx < 0 turns left; "
        "dy > 0 turns down, dy < 0 turns up. The grid overlay shows the view split into 10x10 cells; use the crosshair/view "
        "centre to judge how far to turn to put a target under the crosshair. duration_ms spreads the sweep smoothly.",
        "- click_at(x, y, button): moves the cursor to a point in the 0-1000 coordinate scale shown by the grid overlay "
        "(0,0 is the top-left corner, 1000,1000 the bottom-right) and clicks. It is rejected while a look is in progress.",
        "- Momentary actions (jump, interact, select_slot, press_key, type_text, scroll, click_at) happen once. They are "
        "rejected as busy if they need a key that an active intent is holding - stop that intent first.",
        "- wait(seconds): do nothing new for a while; active intents keep running during the wait. Use it when you started a "
        "timed action and want to see the result on the next screenshot.",
        "- stop_all(): stop every intent and release all keys. finish(summary): the goal is achieved (or impossible) - "
        "stops everything and ends the job, giving the user your summary. ask_user(question): stop everything and ask the "
        "human when you are stuck, need a decision, or the goal is ambiguous; then wait for their answer.",
        "",
        "HOW TO PLAY:",
        "- Work in short steps: take a bounded action (about 1-5 seconds of movement/mining/aiming at a time), then look at "
        "the next screenshot and adjust. Prefer a few small verified steps over one huge blind action.",
        "- Every screenshot shows a grid overlay with 0-1000 labels for click_at and for reasoning about positions.",
        "- The executor runs in real time: 'Active intents' lists what is held right now with its age and remaining cap; "
        "'Events since your last turn' lists things that finished, expired, were rejected, or focus changes since your "
        "last decision. Read them before deciding.",
        "- If the running intents are already doing the right thing, you may reply with a short text and no tool calls. "
        "Do not send several text-only turns in a row without a tool call - after 3 text-only turns the job pauses as idle. "
        "If you just need more time, call wait(seconds).",
        "- Text replies are shown to the user. Keep them short. Always include parameters that are marked required.",
        "- If a tool result returns ok=false, read the error and correct your call instead of repeating it.",
        "- If the screenshot stays unchanged, your last action had no visible effect: do not repeat it — change "
        "the coordinates/direction or use another tool. An identical action is rejected with 'duplicate_action' "
        "after 2 tries while the screenshot is unchanged, and the job auto-pauses after 5 consecutive repeats.",
        "",
        "SAFETY AND SCOPE:",
        "- Operate only inside the game window. Never try to switch windows, open system menus or type system shortcuts. "
        "The keys Win and Alt are forbidden, and only the listed tools/keys may be used.",
        "- If the user sends an additional instruction while you work, it appears in 'User instructions:' and you must "
        "follow it on the next turn.",
        "- Write finish summaries and ask_user questions in the same language as the user's goal.",
    ]
    extra = (profile.system_prompt_extra or "").strip()
    if extra:
        lines.extend(["", "GAME-SPECIFIC NOTES:", extra])
    return "\n".join(lines)


def profile_prompt_info(profile: Profile, registry: SkillRegistry) -> str:
    bindings = profile.effective_bindings()
    bind_txt = ", ".join(f"{k}={v}" for k, v in bindings.items())
    packs = list(profile.packs or [])
    # Tools that come from non-generic packs (e.g. minecraft helpers).
    extra_tools = [
        t.name
        for t in registry.tools_for_packs(packs)
        if "generic" not in t.packs
    ]
    tools_txt = ", ".join(extra_tools) if extra_tools else "(none)"
    lines = [
        f"Game profile: {profile.name} (id: {profile.id})",
        f"Packs: {', '.join(packs) if packs else '(none)'}",
        f"Bindings: {bind_txt}",
        f"Cursor mode: {profile.cursor_mode}",
        f"Extra pack tools: {tools_txt}",
    ]
    custom = {name: key for name, key in bindings.items() if name not in BINDING_NAMES}
    if custom:
        custom_txt = ", ".join(f"{name}={key}" for name, key in custom.items())
        lines.append(
            f"Custom actions (game-specific labels defined by the user): {custom_txt}. "
            "Trigger a custom action with press_key(key=<bound key>) for a keyboard key; "
            "mouse buttons are triggered with click_at (or the matching attack/use tool)."
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------- state text
def format_elapsed(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def _format_args(args: dict[str, Any]) -> str:
    parts: list[str] = []
    for k, v in args.items():
        if isinstance(v, str):
            parts.append(f"{k}={v}")
        elif isinstance(v, float) and v.is_integer():
            parts.append(f"{k}={int(v)}")
        else:
            parts.append(f"{k}={v}")
    return ", ".join(parts)


def _format_event(ev: dict[str, Any]) -> str:
    typ = ev.get("type")
    tool = ev.get("tool", "?")
    if typ == "finished":
        return f"{tool} finished after {float(ev.get('elapsed_s', 0.0)):.1f}s"
    if typ == "expired":
        return f"{tool} expired after {float(ev.get('elapsed_s', 0.0)):.1f}s (auto-stop cap reached)"
    if typ == "rejected":
        return f"{tool} rejected: {ev.get('error', 'unknown error')}"
    if typ == "focus_lost":
        return "focus lost: all inputs released"
    return json.dumps(ev, ensure_ascii=False)


def format_state_text(
    *,
    step: int,
    active_elapsed: float,
    goal: str,
    intents: list[ActiveIntentInfo],
    events: list[dict[str, Any]],
    instructions: list[str],
    stalled_steps: int = 0,
) -> str:
    lines = [f"t={format_elapsed(active_elapsed)} | step {step} | goal: {goal}"]
    if stalled_steps >= 2:
        lines.append(
            f"WARNING: the screenshot has not changed for {stalled_steps} steps — your recent actions had no "
            "visible effect. Do not repeat the same action; change position/tool or ask_user/finish."
        )
    if intents:
        lines.append("Active intents:")
        for it in intents:
            args_s = _format_args(it.args)
            age = f"{it.age_s:.1f}s"
            if it.cap_remaining_s is not None:
                cap = f"(auto-stop in {it.cap_remaining_s:.1f}s)"
            else:
                cap = ""
            lines.append(f"- {it.channel}: {it.tool}({args_s}) — running {age} {cap}".rstrip())
    else:
        lines.append("Active intents: (none)")

    if events:
        lines.append("Events since your last turn:")
        for ev in events:
            lines.append(f"- {_format_event(ev)}")
    else:
        lines.append("Events since your last turn: (none)")

    if instructions:
        lines.append("User instructions:")
        for ins in instructions:
            lines.append(f"- {ins}")
    return "\n".join(lines)


# ---------------------------------------------------------------------- conversation
class Conversation:
    """Rolling chat history grouped in turns: user -> assistant -> tool results."""

    def __init__(self, system_prompt: str, goal: str, goal_info: str) -> None:
        self._system_prompt = system_prompt
        goal_text = f"Goal: {goal}"
        if goal_info:
            goal_text += "\n\n" + goal_info
        self._goal_msg = {"role": "user", "content": goal_text}
        self._turns: list[dict[str, Any]] = []

    @property
    def turn_count(self) -> int:
        return len(self._turns)

    def add_user(self, state_text: str, jpeg: bytes) -> None:
        msg: dict[str, Any] = {"role": "user", "content": state_text}
        if jpeg:
            msg["images"] = [base64.b64encode(jpeg).decode("ascii")]
        self._turns.append({"user": msg, "assistant": None, "tools": []})

    def add_assistant(self, content: str, tool_calls: list[dict[str, Any]]) -> None:
        msg: dict[str, Any] = {"role": "assistant", "content": content or ""}
        if tool_calls:
            msg["tool_calls"] = [
                {"function": {"name": tc.get("name", ""), "arguments": tc.get("arguments", {})}}
                for tc in tool_calls
            ]
        if not self._turns or self._turns[-1]["assistant"] is not None:
            self._turns.append({"user": None, "assistant": msg, "tools": []})
        else:
            self._turns[-1]["assistant"] = msg

    def add_tool_result(self, name: str, result: dict[str, Any]) -> None:
        msg = {
            "role": "tool",
            "tool_name": name,
            "content": json.dumps(result, ensure_ascii=False),
        }
        if not self._turns:
            self._turns.append({"user": None, "assistant": None, "tools": [msg]})
        else:
            self._turns[-1]["tools"].append(msg)

    def rollback_last_user(self) -> bool:
        if not self._turns:
            return False
        last = self._turns[-1]
        if last["user"] is None:
            return False
        if last["assistant"] is not None or last["tools"]:
            return False
        self._turns.pop()
        return True

    def build(self, *, history_steps: int, image_history: int) -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._system_prompt},
            dict(self._goal_msg),
        ]
        steps = max(0, int(history_steps))
        # The newest turn is the request being made right now: never drop it,
        # even when history is disabled.
        turns = self._turns[-steps:] if steps > 0 else self._turns[-1:]
        # The newest screenshot is the model's only view of the game, so keep it
        # even when image_history is 0 (0 and 1 both mean "current image only").
        img_count = max(1, int(image_history))
        keep_image_from = len(turns) - img_count if turns else 0
        for idx, turn in enumerate(turns):
            keep_images = idx >= keep_image_from
            user = turn["user"]
            if user is not None:
                msg = dict(user)
                if not keep_images:
                    msg.pop("images", None)
                else:
                    msg["images"] = list(user.get("images") or [])
                    if not msg["images"]:
                        msg.pop("images", None)
                messages.append(msg)
            assistant = turn["assistant"]
            if assistant is not None:
                msg = dict(assistant)
                if "tool_calls" in msg:
                    msg["tool_calls"] = list(msg["tool_calls"])
                messages.append(msg)
            for tool in turn["tools"]:
                messages.append(dict(tool))
        return messages
