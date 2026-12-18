"""Prompt builders, tool schemas and Conversation history tests."""
from __future__ import annotations

import base64
import json

from gameplayer.config import AppConfig
from gameplayer.models import ActiveIntentInfo
from gameplayer.profiles import BUILTIN_PROFILES, Profile
from gameplayer.prompts import (
    Conversation,
    build_system_prompt,
    build_tool_schemas,
    format_elapsed,
    format_state_text,
    profile_prompt_info,
    tool_schema_for,
)
from gameplayer.skills.packs import build_registry


def _schemas(packs=("generic",), wait_max=30.0):
    reg = build_registry()
    return reg, build_tool_schemas(reg, packs, wait_max_seconds=wait_max)


def test_tool_schemas_cover_all_16_tools_and_shapes():
    reg, schemas = _schemas(["generic"])
    names = [s["function"]["name"] for s in schemas]
    expected = {
        "finish", "ask_user", "stop_all", "wait", "stop",
        "move", "look", "attack", "use",
        "jump", "interact", "select_slot", "press_key", "type_text", "scroll", "click_at",
    }
    assert set(names) == expected
    assert len(names) == 16
    assert "mc_sprint_forward" not in names
    by_name = {s["function"]["name"]: s for s in schemas}

    for s in schemas:
        assert s["type"] == "function"
        fn = s["function"]
        assert isinstance(fn["description"], str) and fn["description"]
        assert fn["parameters"]["type"] == "object"
        assert isinstance(fn["parameters"]["properties"], dict)

    # stop enum channels
    stop = by_name["stop"]["function"]["parameters"]
    assert stop["properties"]["channel"]["enum"] == ["move", "look", "attack", "use"]
    assert stop["required"] == ["channel"]

    # finish / ask_user required strings
    assert by_name["finish"]["function"]["parameters"]["required"] == ["summary"]
    assert by_name["finish"]["function"]["parameters"]["properties"]["summary"]["type"] == "string"
    assert by_name["ask_user"]["function"]["parameters"]["required"] == ["question"]

    # stop_all takes no params
    assert by_name["stop_all"]["function"]["parameters"]["properties"] == {}

    # wait min 1 and max from config
    wait = by_name["wait"]["function"]["parameters"]
    assert wait["required"] == ["seconds"]
    assert wait["properties"]["seconds"]["minimum"] == 1
    assert wait["properties"]["seconds"]["maximum"] == 30.0

    # move enum direction, optional sprint and seconds
    move = by_name["move"]["function"]["parameters"]
    assert set(move["properties"]["direction"]["enum"]) == {"forward", "backward", "left", "right"}
    assert "direction" in move["required"]
    assert "seconds" not in move["required"]
    assert "sprint" not in move["required"]
    assert move["properties"]["sprint"]["type"] == "boolean"

    # look requires dx and dy
    look = by_name["look"]["function"]["parameters"]
    assert set(look["required"]) == {"dx", "dy"}
    assert look["properties"]["duration_ms"]["default"] == 200

    # click_at bounds
    click = by_name["click_at"]["function"]["parameters"]
    assert click["properties"]["x"]["minimum"] == 0 and click["properties"]["x"]["maximum"] == 1000
    assert click["properties"]["button"]["enum"] == ["left", "right", "middle"]

    # minecraft pack adds its tools
    reg2 = build_registry()
    schemas2 = build_tool_schemas(reg2, ["generic", "minecraft"])
    names2 = {s["function"]["name"] for s in schemas2}
    assert {"mc_sprint_forward", "mc_mine"} <= names2
    assert len(names2) == 18


def test_schema_shape_matches_registry_params():
    reg = build_registry()
    spec = reg.get("select_slot")
    schema = tool_schema_for(spec)
    props = schema["function"]["parameters"]["properties"]
    assert props["n"]["type"] == "integer"
    assert props["n"]["minimum"] == 1 and props["n"]["maximum"] == 9
    assert schema["function"]["parameters"]["required"] == ["n"]
    # JSON serialisable
    json.dumps(schema)


def test_wait_max_is_configurable():
    _, schemas = _schemas(["generic"], wait_max=15.0)
    wait = [s for s in schemas if s["function"]["name"] == "wait"][0]
    assert wait["function"]["parameters"]["properties"]["seconds"]["maximum"] == 15.0


def test_system_prompt_mentions_continuation_rules_and_extra():
    prof = BUILTIN_PROFILES()[1]  # minecraft
    cfg = AppConfig()
    prompt = build_system_prompt(prof, cfg)
    low = prompt.lower()
    for needle in ("continue", "until you replace or stop", "do not repeat", "0-1000",
                   "finish", "ask_user", "win", "alt", "look", "click_at", "wait", "stop_all",
                   "duplicate_action"):
        assert needle in low, needle
    assert prof.system_prompt_extra in prompt
    assert "15" in prompt  # intent cap seconds mentioned
    plain = build_system_prompt(Profile(id="g", name="G"), cfg)
    assert "until you replace or stop" in plain.lower()
    assert plain != prompt


def test_profile_prompt_info_lists_bindings_and_packs():
    reg = build_registry()
    mc = BUILTIN_PROFILES()[1]
    info = profile_prompt_info(mc, reg)
    assert "Minecraft" in info
    for binding in ("forward", "attack", "use", "jump", "sprint"):
        assert binding in info
    assert "w" in info and "mouse_left" in info
    assert "mc_sprint_forward" in info
    generic = profile_prompt_info(BUILTIN_PROFILES()[0], reg)
    assert "mc_sprint_forward" not in generic
    assert "Custom actions" not in generic

    custom = Profile(id="c", name="Custom", bindings={"ใช้ skill ๆลๆ": "r"})
    custom_info = profile_prompt_info(custom, reg)
    assert "ใช้ skill ๆลๆ=r" in custom_info
    assert "Custom actions" in custom_info and "press_key" in custom_info


def test_format_elapsed():
    assert format_elapsed(0) == "00:00"
    assert format_elapsed(42) == "00:42"
    assert format_elapsed(125.9) == "02:05"
    assert format_elapsed(3600) == "60:00"


def test_format_state_text_lists_intents_events_instructions():
    intents = [
        ActiveIntentInfo(channel="move", tool="move", args={"direction": "forward"}, age_s=3.2, cap_remaining_s=11.8),
        ActiveIntentInfo(channel="attack", tool="attack", args={}, age_s=1.0, cap_remaining_s=None),
    ]
    events = [
        {"type": "finished", "channel": "look", "tool": "look", "args": {}, "elapsed_s": 0.2},
        {"type": "expired", "channel": "use", "tool": "use", "args": {}, "elapsed_s": 15.0},
        {"type": "rejected", "channel": None, "tool": "jump", "args": {}, "error": "key 'w' is busy"},
    ]
    text = format_state_text(
        step=7,
        active_elapsed=42.0,
        goal="reach the village",
        intents=intents,
        events=events,
        instructions=["go left", "then mine wood"],
    )
    assert "t=00:42" in text and "step 7" in text and "goal: reach the village" in text
    assert "move(direction=forward)" in text
    assert "auto-stop in 11.8s" in text
    assert "look finished after 0.2s" in text
    assert "use expired after 15.0s" in text
    assert "jump rejected: key 'w' is busy" in text
    assert "User instructions:" in text
    assert "go left" in text and "then mine wood" in text

    empty = format_state_text(step=0, active_elapsed=5.0, goal="g", intents=[], events=[], instructions=[])
    assert "(none)" in empty
    assert "User instructions:" not in empty
    assert "WARNING" not in empty

    stalled = format_state_text(
        step=4, active_elapsed=9.0, goal="g", intents=[], events=[], instructions=[], stalled_steps=3
    )
    assert "WARNING" in stalled and "3 steps" in stalled
    not_stalled = format_state_text(
        step=4, active_elapsed=9.0, goal="g", intents=[], events=[], instructions=[], stalled_steps=1
    )
    assert "WARNING" not in not_stalled


def test_conversation_build_trims_history_and_strips_old_images():
    conv = Conversation("SYSTEM PROMPT", "win the game", "profile info here")
    assert conv.turn_count == 0
    for i in range(12):
        conv.add_user(f"state {i}", b"\xff\xd8jpeg" + bytes([i]))
        conv.add_assistant(f"text {i}", [{"name": "move", "arguments": {"direction": "forward"}}] if i == 11 else [])
        conv.add_tool_result("move", {"ok": True, "i": i})
    assert conv.turn_count == 12

    msgs = conv.build(history_steps=8, image_history=1)
    assert msgs[0] == {"role": "system", "content": "SYSTEM PROMPT"}
    goal_msg = msgs[1]
    assert goal_msg["role"] == "user"
    assert "win the game" in goal_msg["content"] and "profile info here" in goal_msg["content"]
    assert "images" not in goal_msg

    rest = msgs[2:]
    assistant_msgs = [m for m in rest if m["role"] == "assistant"]
    assert len(assistant_msgs) == 8
    assert assistant_msgs[0]["content"] == "text 4"
    assert assistant_msgs[-1]["content"] == "text 11"
    user_msgs = [m for m in rest if m["role"] == "user"]
    assert len(user_msgs) == 8
    with_images = [m for m in user_msgs if "images" in m]
    assert len(with_images) == 1
    assert with_images[0]["content"] == "state 11"
    assert base64.b64decode(with_images[0]["images"][0]) == b"\xff\xd8jpeg\x0b"
    # tool results kept alongside their turn
    assert any(m["role"] == "tool" and m["tool_name"] == "move" for m in rest)
    assert rest[-1]["role"] == "tool"

    msgs2 = conv.build(history_steps=8, image_history=2)
    with_two = [m for m in msgs2 if m["role"] == "user" and "images" in m]
    assert {m["content"] for m in with_two} == {"state 10", "state 11"}

    # image_history=0 still sends the newest screenshot (it is the current view,
    # not history) and history_steps=0 still sends the newest turn.
    msgs0 = conv.build(history_steps=3, image_history=0)
    user0 = [m for m in msgs0 if m["role"] == "user"][1:]
    assert [m["content"] for m in user0] == ["state 9", "state 10", "state 11"]
    assert [m["content"] for m in user0 if "images" in m] == ["state 11"]

    msgs_no_history = conv.build(history_steps=0, image_history=1)
    user_last = [m for m in msgs_no_history if m["role"] == "user"][1:]
    assert [m["content"] for m in user_last] == ["state 11"]
    assert "images" in user_last[0]


def test_conversation_rollback_last_user_only_when_unanswered():
    conv = Conversation("SYS", "goal", "")
    conv.add_user("s0", b"img")
    conv.add_assistant("a0", [{"name": "look", "arguments": {"dx": 1, "dy": 2, "duration_ms": 0}}])
    conv.add_tool_result("look", {"ok": True})
    assert conv.turn_count == 1
    conv.add_user("pending", b"img2")
    assert conv.turn_count == 2
    assert conv.rollback_last_user() is True
    assert conv.turn_count == 1
    msgs = conv.build(history_steps=8, image_history=1)
    assert not any("pending" in str(m.get("content", "")) for m in msgs)
    # last turn has an assistant+tools, rollback must refuse
    assert conv.rollback_last_user() is False
    assert conv.turn_count == 1
    # a pending user that already has a tool result is also not rolled back
    conv.add_user("u2", b"img3")
    conv.add_tool_result("move", {"ok": True})
    assert conv.rollback_last_user() is False
    # empty conversation
    assert Conversation("S", "g", "").rollback_last_user() is False


def test_assistant_tool_calls_shape_and_tool_result_json():
    conv = Conversation("SYS", "goal", "")
    conv.add_user("state", b"")
    tcs = [
        {"id": "call_0", "name": "move", "arguments": {"direction": "forward"}},
        {"id": "call_1", "name": "look", "arguments": {"dx": 10, "dy": 0}},
    ]
    conv.add_assistant("moving", tcs)
    conv.add_tool_result("move", {"ok": True, "tool": "move", "channel": "move"})
    msgs = conv.build(history_steps=8, image_history=1)
    assistant = [m for m in msgs if m["role"] == "assistant"][0]
    assert assistant["content"] == "moving"
    assert assistant["tool_calls"] == [
        {"function": {"name": "move", "arguments": {"direction": "forward"}}},
        {"function": {"name": "look", "arguments": {"dx": 10, "dy": 0}}},
    ]
    tool = [m for m in msgs if m["role"] == "tool"][0]
    assert tool["tool_name"] == "move"
    assert json.loads(tool["content"]) == {"ok": True, "tool": "move", "channel": "move"}
    # assistant with no tool calls omits the key
    conv.add_user("state2", b"")
    conv.add_assistant("just text", [])
    msgs = conv.build(history_steps=8, image_history=1)
    last_assistant = [m for m in msgs if m["role"] == "assistant"][-1]
    assert "tool_calls" not in last_assistant
    # user without image has no images key
    first_user = [m for m in msgs[2:] if m["role"] == "user"][0]
    assert "images" not in first_user
