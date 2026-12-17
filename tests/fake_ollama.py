"""A tiny scripted HTTP server that mimics the Ollama HTTP API for tests."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable


class FakeOllamaServer:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.chat_times: list[float] = []
        self.script: list[dict] = []
        self.models: list[dict] = [
            {"name": "qwen3.5:4b", "model": "qwen3.5:4b", "capabilities": ["vision", "tools", "thinking"]},
        ]
        self.show_caps: dict[str, list[str]] = {
            "qwen3.5:4b": ["vision", "tools", "thinking"],
        }
        self.on_chat: Callable[[dict], None] | None = None
        self._lock = threading.Lock()
        self._index = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return None

            def _send_json(self, status: int, payload: Any) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _read_json(self) -> dict:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    data = json.loads(raw.decode("utf-8"))
                except ValueError:
                    data = {}
                return data if isinstance(data, dict) else {}

            def do_GET(self) -> None:  # noqa: N802
                if self.path.split("?")[0] == "/api/tags":
                    with outer._lock:
                        models = [dict(m) for m in outer.models]
                    self._send_json(200, {"models": models})
                    return
                self._send_json(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                path = self.path.split("?")[0]
                body = self._read_json()
                if path == "/api/show":
                    model = body.get("model", "")
                    with outer._lock:
                        if model in outer.show_caps:
                            caps = list(outer.show_caps[model])
                            self._send_json(200, {"capabilities": caps})
                            return
                        for m in outer.models:
                            if m.get("name") == model or m.get("model") == model:
                                self._send_json(200, {"capabilities": list(m.get("capabilities") or [])})
                                return
                    self._send_json(404, {"error": f"model '{model}' not found"})
                    return
                if path == "/api/chat":
                    outer._handle_chat(self, body)
                    return
                self._send_json(404, {"error": "not found"})

        # Binding to port 0 can occasionally fail with WinError 10013 when the OS
        # hands out a port inside a Hyper-V/WinNAT excluded range; retry with a
        # fresh ephemeral port in that case.
        last_exc: OSError | None = None
        for _ in range(25):
            try:
                self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
                break
            except OSError as exc:
                last_exc = exc
                time.sleep(0.05)
        else:
            assert last_exc is not None
            raise last_exc
        self._server.daemon_threads = True
        self._server.fake = self  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._server.serve_forever, name="fake-ollama", daemon=True)
        self._thread.start()

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def push(self, entry: dict) -> None:
        with self._lock:
            self.script.append(entry)

    def _pop_script(self) -> dict | None:
        with self._lock:
            if self._index >= len(self.script):
                return None
            entry = self.script[self._index]
            self._index += 1
            return entry

    def _handle_chat(self, handler: BaseHTTPRequestHandler, body: dict) -> None:
        with self._lock:
            self.requests.append(body)
            self.chat_times.append(time.monotonic())
            hook = self.on_chat
        if hook is not None:
            try:
                hook(body)
            except Exception:
                pass
        entry = self._pop_script()
        if entry is None:
            handler._send_json(500, {"error": "fake server has no scripted response"})
            return
        status = int(entry.get("status", 200))
        if status != 200:
            handler._send_json(status, {"error": entry.get("error", f"scripted status {status}")})
            return

        content = str(entry.get("content", ""))
        thinking = str(entry.get("thinking", ""))
        tool_calls = list(entry.get("tool_calls") or [])
        delay = float(entry.get("chunk_delay_s", 0.0))
        total_ms = float(entry.get("total_ms", 100.0))
        eval_count = int(entry.get("eval_count", 10))
        model = body.get("model", "fake")

        handler.send_response(200)
        handler.send_header("Content-Type", "application/x-ndjson")
        handler.end_headers()

        def write_line(obj: dict) -> bool:
            try:
                handler.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
                handler.wfile.flush()
                return True
            except (BrokenPipeError, ConnectionResetError, OSError):
                return False

        chunks = [content[i:i + 2] for i in range(0, len(content), 2)]
        first = True
        try:
            for chunk in chunks:
                if not first and delay > 0:
                    time.sleep(delay)
                msg: dict[str, Any] = {"role": "assistant", "content": chunk}
                if first and thinking:
                    msg["thinking"] = thinking
                first = False
                if not write_line({"model": model, "message": msg, "done": False}):
                    return
            if tool_calls:
                if chunks and delay > 0:
                    time.sleep(delay)
                ollama_tcs = [
                    {"function": {"name": tc.get("name", ""), "arguments": tc.get("arguments")}}
                    for tc in tool_calls
                ]
                if not write_line({
                    "model": model,
                    "message": {"role": "assistant", "content": "", "tool_calls": ollama_tcs},
                    "done": False,
                }):
                    return
            if delay > 0 and (chunks or tool_calls):
                time.sleep(delay)
            write_line({
                "model": model,
                "message": {"role": "assistant", "content": ""},
                "done": True,
                "total_duration": int(total_ms * 1_000_000),
                "eval_count": eval_count,
            })
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def close(self) -> None:
        try:
            self._server.shutdown()
        except Exception:
            pass
        try:
            self._server.server_close()
        except Exception:
            pass
        try:
            self._thread.join(1.0)
        except Exception:
            pass
