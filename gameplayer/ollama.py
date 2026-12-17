"""Minimal Ollama HTTP client: model listing, capabilities, streaming chat."""
from __future__ import annotations

import json
import queue
import threading
from dataclasses import dataclass, field
from typing import Any

import httpx


class OllamaError(RuntimeError):
    """Ollama is unreachable, returned an error, or sent an invalid reply."""


@dataclass
class ModelInfo:
    name: str
    capabilities: list[str] = field(default_factory=list)


@dataclass
class ChatResult:
    content: str = ""
    thinking: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    aborted: bool = False
    total_duration_ms: float | None = None
    eval_count: int | None = None


def _normalize_tool_call(index: int, raw: Any) -> dict[str, Any]:
    name = "unknown"
    args: Any = None
    if isinstance(raw, dict):
        func = raw.get("function")
        if not isinstance(func, dict):
            func = raw
        name = str(func.get("name") or "unknown")
        args = func.get("arguments")
    if isinstance(args, dict):
        arguments: Any = args
    elif isinstance(args, str):
        try:
            arguments = json.loads(args)
        except ValueError:
            arguments = {"__parse_error__": args}
    elif args is None:
        arguments = {}
    else:
        arguments = {"__parse_error__": repr(args)}
    return {"id": f"call_{index}", "name": name, "arguments": arguments}


class OllamaClient:
    def __init__(self, base_url: str, timeout_s: float = 60.0) -> None:
        self.base_url = str(base_url).rstrip("/")
        self.timeout_s = float(timeout_s)
        self._client = httpx.Client(
            trust_env=False,
            timeout=httpx.Timeout(
                connect=max(0.1, min(5.0, self.timeout_s)),
                read=self.timeout_s,
                write=10.0,
                pool=5.0,
            ),
        )

    # ------------------------------------------------------------------ lifecycle
    def close(self) -> None:
        try:
            self._client.close()
        except Exception:
            pass

    def __enter__(self) -> "OllamaClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ------------------------------------------------------------------ models
    def list_models(self) -> list[ModelInfo]:
        try:
            resp = self._client.get(f"{self.base_url}/api/tags")
        except httpx.HTTPError as exc:
            raise OllamaError(f"cannot reach Ollama at {self.base_url}: {exc}") from exc
        if resp.status_code >= 400:
            raise OllamaError(f"Ollama /api/tags returned HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise OllamaError(f"Ollama /api/tags returned invalid JSON: {exc}") from exc
        out: list[ModelInfo] = []
        for m in (data.get("models") or []) if isinstance(data, dict) else []:
            if not isinstance(m, dict):
                continue
            name = str(m.get("name") or m.get("model") or "").strip()
            if not name:
                continue
            caps = m.get("capabilities")
            caps_list = [str(c) for c in caps] if isinstance(caps, list) else []
            out.append(ModelInfo(name=name, capabilities=caps_list))
        return out

    def show_model(self, model: str) -> list[str]:
        try:
            resp = self._client.post(f"{self.base_url}/api/show", json={"model": model})
        except httpx.HTTPError as exc:
            raise OllamaError(f"cannot reach Ollama at {self.base_url}: {exc}") from exc
        if resp.status_code >= 400:
            raise OllamaError(f"model '{model}' not found (HTTP {resp.status_code})")
        try:
            data = resp.json()
        except ValueError as exc:
            raise OllamaError(f"Ollama /api/show returned invalid JSON: {exc}") from exc
        caps = data.get("capabilities") if isinstance(data, dict) else None
        if not isinstance(caps, list):
            return []
        return [str(c) for c in caps]

    def capabilities(self, model: str) -> list[str]:
        caps = self.show_model(model)
        if caps:
            return caps
        for info in self.list_models():
            if info.name == model or info.name.split(":")[0] == model:
                return list(info.capabilities)
        return []

    # ------------------------------------------------------------------ chat
    def chat(
        self,
        model: str,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        think: bool = False,
        temperature: float = 0.2,
        num_ctx: int = 8192,
        cancel: threading.Event | None = None,
    ) -> ChatResult:
        cancel = cancel or threading.Event()
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "think": bool(think),
            "options": {"temperature": float(temperature), "num_ctx": int(num_ctx)},
        }
        if tools:
            body["tools"] = tools

        content_parts: list[str] = []
        thinking_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        total_duration_ms: float | None = None
        eval_count: int | None = None
        done_seen = False

        if cancel.is_set():
            return ChatResult(aborted=True)

        lines: "queue.Queue[Any]" = queue.Queue()
        done_marker = object()
        errors: list[BaseException] = []

        try:
            with self._client.stream("POST", f"{self.base_url}/api/chat", json=body) as resp:
                if resp.status_code >= 400:
                    try:
                        detail = resp.read().decode("utf-8", errors="replace")[:300]
                    except Exception:
                        detail = ""
                    raise OllamaError(f"Ollama /api/chat returned HTTP {resp.status_code}: {detail}")

                def _reader() -> None:
                    try:
                        for line in resp.iter_lines():
                            if line:
                                lines.put(line)
                    except BaseException as exc:  # noqa: BLE001
                        errors.append(exc)
                    finally:
                        lines.put(done_marker)

                reader = threading.Thread(target=_reader, name="ollama-chat-reader", daemon=True)
                reader.start()

                while True:
                    if cancel.is_set():
                        try:
                            resp.close()
                        except Exception:
                            pass
                        return ChatResult(
                            content="".join(content_parts),
                            thinking="".join(thinking_parts),
                            tool_calls=tool_calls,
                            aborted=True,
                        )
                    try:
                        item = lines.get(timeout=0.05)
                    except queue.Empty:
                        if errors:
                            break
                        continue
                    if item is done_marker:
                        break
                    if cancel.is_set():
                        try:
                            resp.close()
                        except Exception:
                            pass
                        return ChatResult(
                            content="".join(content_parts),
                            thinking="".join(thinking_parts),
                            tool_calls=tool_calls,
                            aborted=True,
                        )
                    try:
                        chunk = json.loads(item)
                    except ValueError:
                        continue
                    if not isinstance(chunk, dict):
                        continue
                    if "error" in chunk and chunk.get("error"):
                        raise OllamaError(f"Ollama error: {chunk['error']}")
                    msg = chunk.get("message")
                    if isinstance(msg, dict):
                        c = msg.get("content")
                        if isinstance(c, str) and c:
                            content_parts.append(c)
                        t = msg.get("thinking")
                        if isinstance(t, str) and t:
                            thinking_parts.append(t)
                        tcs = msg.get("tool_calls")
                        if isinstance(tcs, list):
                            for raw_tc in tcs:
                                tool_calls.append(_normalize_tool_call(len(tool_calls), raw_tc))
                    if chunk.get("done"):
                        td = chunk.get("total_duration")
                        if isinstance(td, (int, float)):
                            total_duration_ms = float(td) / 1_000_000.0
                        ec = chunk.get("eval_count")
                        if isinstance(ec, int):
                            eval_count = ec
                        done_seen = True
                        break
                # Let the reader finish its own cleanup before the response is
                # closed by the context manager.
                if done_seen:
                    reader.join(0.5)
        except OllamaError:
            raise
        except httpx.HTTPError as exc:
            raise OllamaError(f"Ollama request failed: {exc}") from exc
        except OSError as exc:
            raise OllamaError(f"Ollama request failed: {exc}") from exc

        if errors and not done_seen:
            if cancel.is_set():
                return ChatResult(
                    content="".join(content_parts),
                    thinking="".join(thinking_parts),
                    tool_calls=tool_calls,
                    aborted=True,
                )
            raise OllamaError(f"Ollama stream interrupted: {errors[0]}")

        return ChatResult(
            content="".join(content_parts),
            thinking="".join(thinking_parts),
            tool_calls=tool_calls,
            aborted=cancel.is_set(),
            total_duration_ms=total_duration_ms,
            eval_count=eval_count,
        )
