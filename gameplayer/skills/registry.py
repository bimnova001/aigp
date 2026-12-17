"""Skill/tool registry, parameter validation and the SkillContext given to generators."""
from __future__ import annotations

import math
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Iterator

from ..models import Rect
from ..profiles import Profile

TICK = 1.0 / 60.0


class ParamError(ValueError):
    """Invalid tool arguments (reported back to the model)."""


@dataclass(frozen=True)
class Param:
    type: str = "number"  # "number" | "integer" | "string" | "boolean"
    description: str = ""
    default: Any = None
    minimum: float | None = None
    maximum: float | None = None
    enum: tuple[Any, ...] | None = None
    required: bool = False


def _coerce(name: str, param: Param, value: Any) -> Any:
    t = param.type
    if t == "boolean":
        if not isinstance(value, bool):
            raise ParamError(f"parameter '{name}' must be a boolean")
        out: Any = value
    elif t == "string":
        if not isinstance(value, str):
            raise ParamError(f"parameter '{name}' must be a string")
        out = value
    elif t in ("number", "integer"):
        if isinstance(value, bool):
            raise ParamError(f"parameter '{name}' must be a {t}")
        if not isinstance(value, (int, float, str)):
            raise ParamError(f"parameter '{name}' must be a {t}")
        try:
            num = float(value)
        except (TypeError, ValueError):
            raise ParamError(f"parameter '{name}' must be a number") from None
        if math.isnan(num) or math.isinf(num):
            raise ParamError(f"parameter '{name}' must be a finite number")
        if t == "integer":
            if num != int(num):
                raise ParamError(f"parameter '{name}' must be an integer")
            num = int(num)
        out = num
    else:  # pragma: no cover - programmer error
        raise ParamError(f"parameter '{name}' has unsupported type '{t}'")

    if param.enum is not None and out not in param.enum:
        raise ParamError(f"parameter '{name}' must be one of {list(param.enum)}")

    if t in ("number", "integer"):
        if param.minimum is not None and out < param.minimum:
            out = param.minimum
        if param.maximum is not None and out > param.maximum:
            out = param.maximum
        if t == "integer":
            out = int(out)
        else:
            out = float(out)
    return out


def validate_params(params: dict[str, Param], args: Any) -> dict[str, Any]:
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ParamError("arguments must be a JSON object")
    for key in args:
        if key not in params:
            raise ParamError(f"unknown parameter '{key}'")
    result: dict[str, Any] = {}
    for name, param in params.items():
        if name in args and args[name] is not None:
            result[name] = _coerce(name, param, args[name])
        elif param.required:
            raise ParamError(f"missing required parameter '{name}'")
        elif param.default is not None:
            result[name] = param.default
    return result


@dataclass
class ToolSpec:
    name: str
    kind: str  # "intent" | "action"
    channel: str | None
    description: str
    handler: Callable[["SkillContext"], Iterator[float]]
    params: dict[str, Param] = field(default_factory=dict)
    packs: tuple[str, ...] = ("generic",)


class SkillRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def _register(self, spec: ToolSpec) -> None:
        if spec.name in self._tools:
            raise ValueError(f"tool '{spec.name}' already registered")
        self._tools[spec.name] = spec

    def register_intent(
        self,
        name: str,
        channel: str,
        description: str,
        handler: Callable[["SkillContext"], Iterator[float]],
        params: dict[str, Param] | None = None,
        packs: Iterable[str] = ("generic",),
    ) -> None:
        self._register(
            ToolSpec(
                name=name,
                kind="intent",
                channel=channel,
                description=description,
                handler=handler,
                params=dict(params or {}),
                packs=tuple(packs),
            )
        )

    def register_action(
        self,
        name: str,
        description: str,
        handler: Callable[["SkillContext"], Iterator[float]],
        params: dict[str, Param] | None = None,
        packs: Iterable[str] = ("generic",),
    ) -> None:
        self._register(
            ToolSpec(
                name=name,
                kind="action",
                channel=None,
                description=description,
                handler=handler,
                params=dict(params or {}),
                packs=tuple(packs),
            )
        )

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def tools_for_packs(self, packs: Iterable[str]) -> list[ToolSpec]:
        wanted = set(packs)
        return [spec for spec in self._tools.values() if wanted.intersection(spec.packs)]

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def packs(self) -> list[str]:
        """All skill-pack names referenced by registered tools, sorted."""
        return sorted({p for spec in self._tools.values() for p in spec.packs})


class SkillContext:
    """Runtime context handed to a skill generator.

    ``clock`` must be the executor's *active* clock (pauses when the executor is
    paused or unfocused) so that durations naturally exclude paused time.
    """

    def __init__(
        self,
        *,
        input: Any,
        params: dict[str, Any],
        profile: Profile,
        clock: Callable[[], float],
        stop: threading.Event | None = None,
        rect_provider: Callable[[], Rect | None] | None = None,
    ) -> None:
        self.input = input
        self.params = params
        self.profile = profile
        self._clock = clock
        self.stop = stop or threading.Event()
        self._rect_provider = rect_provider
        self.held: set[str] = set()
        self.notes: list[str] = []

    def now(self) -> float:
        return self._clock()

    def binding(self, name: str) -> str:
        bindings = self.profile.effective_bindings()
        if name not in bindings or not bindings[name]:
            raise ParamError(f"no key binding for '{name}' in profile '{self.profile.id}'")
        return bindings[name]

    def press(self, token: str) -> None:
        self.input.press(token)
        self.held.add(token)

    def release(self, token: str) -> None:
        try:
            self.input.release(token)
        finally:
            self.held.discard(token)

    @contextmanager
    def holding(self, *tokens: str) -> Iterator[None]:
        pressed: list[str] = []
        try:
            for token in tokens:
                self.press(token)
                pressed.append(token)
            yield
        finally:
            for token in reversed(pressed):
                self.release(token)

    def release_held(self) -> None:
        for token in list(self.held):
            try:
                self.input.release(token)
            finally:
                self.held.discard(token)

    def rect(self) -> Rect | None:
        return self._rect_provider() if self._rect_provider else None

    def say(self, text: str) -> None:
        self.notes.append(str(text))

    def log(self, data: Any) -> None:
        self.notes.append(str(data))

