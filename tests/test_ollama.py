"""Ollama client tests against a scripted local fake server."""
from __future__ import annotations

import threading
import time

import pytest

from gameplayer.ollama import ChatResult, ModelInfo, OllamaClient, OllamaError
from tests.fake_ollama import FakeOllamaServer


@pytest.fixture
def server():
    s = FakeOllamaServer()
    yield s
    s.close()


@pytest.fixture
def client(server):
    c = OllamaClient(server.base_url, timeout_s=5.0)
    yield c
    c.close()


def test_list_models_parses_capabilities(client):
    models = client.list_models()
    assert all(isinstance(m, ModelInfo) for m in models)
    by_name = {m.name: m for m in models}
    assert "qwen3.5:4b" in by_name
    caps = by_name["qwen3.5:4b"].capabilities
    assert {"vision", "tools", "thinking"} <= set(caps)


def test_show_model_caps_and_error_on_unknown(server, client):
    assert client.show_model("qwen3.5:4b") == ["vision", "tools", "thinking"]
    assert client.capabilities("qwen3.5:4b") == ["vision", "tools", "thinking"]
    with pytest.raises(OllamaError):
        client.show_model("does-not-exist:1b")
    # capabilities falls back to /api/tags when /api/show returns an empty list
    server.show_caps["fallback:1b"] = []
    server.models.append({"name": "fallback:1b", "capabilities": ["vision"]})
    assert client.capabilities("fallback:1b") == ["vision"]
    # missing capabilities key yields an empty list, not a crash
    server.show_caps["nocaps:1b"] = []
    assert client.show_model("nocaps:1b") == []


def test_chat_accumulates_streamed_content_and_metrics(server, client):
    server.push({"content": "hello world", "thinking": "plan", "total_ms": 100, "eval_count": 10})
    res = client.chat("qwen3.5:4b", [{"role": "user", "content": "hi"}])
    assert isinstance(res, ChatResult)
    assert res.content == "hello world"
    assert res.thinking == "plan"
    assert res.tool_calls == []
    assert res.aborted is False
    assert res.total_duration_ms == pytest.approx(100.0, abs=1.0)
    assert res.eval_count == 10


def test_chat_parses_tool_calls_with_variants(server, client):
    server.push({
        "content": "",
        "tool_calls": [
            {"name": "move", "arguments": {"direction": "forward"}},
            {"name": "look", "arguments": '{"dx": 5, "dy": -2}'},
            {"name": "press_key", "arguments": "{broken"},
            {"name": "scroll", "arguments": 5},
        ],
    })
    res = client.chat("qwen3.5:4b", [{"role": "user", "content": "go"}])
    assert [tc["name"] for tc in res.tool_calls] == ["move", "look", "press_key", "scroll"]
    assert [tc["id"] for tc in res.tool_calls] == ["call_0", "call_1", "call_2", "call_3"]
    assert res.tool_calls[0]["arguments"] == {"direction": "forward"}
    assert res.tool_calls[1]["arguments"] == {"dx": 5, "dy": -2}
    assert res.tool_calls[2]["arguments"] == {"__parse_error__": "{broken"}
    assert "__parse_error__" in res.tool_calls[3]["arguments"]


def test_chat_sends_tools_think_and_options(server, client):
    server.push({"content": "ok"})
    tools = [{"type": "function", "function": {"name": "finish", "description": "done", "parameters": {"type": "object", "properties": {}}}}]
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    res = client.chat(
        "qwen3.5:4b",
        messages,
        tools=tools,
        think=False,
        temperature=0.2,
        num_ctx=8192,
    )
    assert res.content == "ok"
    body = server.requests[0]
    assert body["model"] == "qwen3.5:4b"
    assert body["messages"] == messages
    assert body["tools"] == tools
    assert body["stream"] is True
    assert body["think"] is False
    assert body["options"]["temperature"] == pytest.approx(0.2)
    assert body["options"]["num_ctx"] == 8192

    server.push({"content": "ok2"})
    client.chat("qwen3.5:4b", messages, think=True)
    body2 = server.requests[1]
    assert body2["think"] is True
    assert "tools" not in body2


def test_chat_cancel_mid_stream_returns_aborted_quickly(server, client):
    # 12 chars -> 6 chunks * 0.15s delay ~= 0.75s stream
    server.push({"content": "0123456789ab", "chunk_delay_s": 0.15})
    cancel = threading.Event()
    timer = threading.Timer(0.15, cancel.set)
    timer.start()
    t0 = time.monotonic()
    res = client.chat("qwen3.5:4b", [{"role": "user", "content": "hi"}], cancel=cancel)
    elapsed = time.monotonic() - t0
    timer.cancel()
    assert res.aborted is True
    assert elapsed < 0.6
    # server recorded the request
    assert len(server.requests) == 1


def test_chat_http_error_raises_ollama_error(server, client):
    server.push({"status": 500, "error": "boom"})
    with pytest.raises(OllamaError):
        client.chat("qwen3.5:4b", [{"role": "user", "content": "hi"}])
    server.push({"status": 404, "error": "model missing"})
    with pytest.raises(OllamaError):
        client.chat("nope", [{"role": "user", "content": "hi"}])


def test_chat_connection_refused_raises_ollama_error(server):
    base = server.base_url
    server.close()
    c = OllamaClient(base, timeout_s=1.0)
    try:
        with pytest.raises(OllamaError):
            c.chat("qwen3.5:4b", [{"role": "user", "content": "hi"}])
        with pytest.raises(OllamaError):
            c.list_models()
    finally:
        c.close()
