"""Shared data types."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from PIL import Image


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height


@dataclass
class Frame:
    image: Image.Image
    timestamp: float
    client_rect: Rect
    source: str


@dataclass(frozen=True)
class WindowInfo:
    hwnd: int
    title: str
    process: str

    def label(self) -> str:
        proc = self.process or "?"
        return f"{self.title} — {proc}"


class RunState(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    WAITING_USER = "waiting_user"


@dataclass(frozen=True)
class ActiveIntentInfo:
    channel: str
    tool: str
    args: dict[str, Any]
    age_s: float
    cap_remaining_s: float | None
