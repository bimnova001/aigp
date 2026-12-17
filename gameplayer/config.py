"""Global application configuration: defaults, load/save, data directory."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

ALLOWED_KEYS_DEFAULT: list[str] = [
    *list("abcdefghijklmnopqrstuvwxyz"),
    *list("0123456789"),
    "space", "shift", "ctrl", "tab", "enter", "backspace", "esc",
    "up", "down", "left", "right",
]


@dataclass
class AppConfig:
    ollama_url: str = "http://127.0.0.1:11434"
    model: str = "qwen3.5:4b"
    think: bool = False
    temperature: float = 0.2
    num_ctx: int = 8192
    image_width: int = 1024
    jpeg_quality: int = 80
    grid_overlay: bool = True
    history_steps: int = 8
    image_history: int = 1
    max_steps: int = 300
    max_job_minutes: float = 30.0
    intent_max_seconds: float = 15.0
    look_max_ms: int = 5000
    wait_max_seconds: float = 30.0
    cycle_min_delay_ms: int = 300
    max_actions_per_turn: int = 4
    allowed_keys: list[str] = field(default_factory=lambda: list(ALLOWED_KEYS_DEFAULT))
    stop_hotkey: str = "f9"
    stop_hotkey_enabled: bool = True
    preview_fps: int = 5
    dry_run: bool = False
    runs_to_keep: int = 20
    always_on_top: bool = True
    compact_mode: bool = False
    window_geometry: str = ""
    compact_geometry: str = ""
    request_timeout_s: float = 60.0

    def to_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: Any) -> "AppConfig":
        if not isinstance(data, dict):
            return cls()
        default = cls()
        kwargs: dict[str, Any] = {}
        for f in fields(cls):
            if f.name not in data:
                continue
            kwargs[f.name] = _coerce(data[f.name], getattr(default, f.name))
        try:
            return cls(**kwargs)
        except TypeError:
            return default


def _coerce(value: Any, default: Any) -> Any:
    """Coerce a JSON value to the type of its default; fall back to default."""
    try:
        if isinstance(default, bool):
            return value if isinstance(value, bool) else default
        if isinstance(default, int):
            if isinstance(value, bool):
                return default
            return int(value)
        if isinstance(default, float):
            if isinstance(value, bool):
                return default
            return float(value)
        if isinstance(default, str):
            return value if isinstance(value, str) else default
        if isinstance(default, list):
            return list(value) if isinstance(value, list) else default
    except (TypeError, ValueError):
        return default
    return value


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_config(path: Path) -> AppConfig:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return AppConfig()
    return AppConfig.from_dict(raw)


def save_config(path: Path, cfg: AppConfig) -> None:
    atomic_write_text(Path(path), json.dumps(cfg.to_dict(), ensure_ascii=False, indent=2))


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "AIGamePlayer"
    return Path.home() / ".aigameplayer"

