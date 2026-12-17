"""Skill packs: built-in pack (Minecraft) plus user packs loaded from disk.

A user pack is a ``.py`` file in the packs directory that defines
``register(registry)``. It is executed once when the registry is built.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Iterable

from ..builtin import register_builtin
from ..registry import SkillRegistry
from .minecraft import register_minecraft


def _load_pack_file(path: Path, registry: SkillRegistry) -> None:
    module_name = f"gameplayer_user_pack_{path.stem}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        return
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        register = getattr(module, "register", None)
        if callable(register):
            register(registry)
    except Exception:
        sys.modules.pop(module_name, None)
        raise


def build_registry(
    packs_dir: Path | str | None = None,
    *,
    extra_pack_modules: Iterable[object] = (),
) -> SkillRegistry:
    reg = SkillRegistry()
    register_builtin(reg)
    register_minecraft(reg)
    if packs_dir is not None:
        directory = Path(packs_dir)
        if directory.is_dir():
            for path in sorted(directory.glob("*.py")):
                if path.name.startswith("_"):
                    continue
                try:
                    _load_pack_file(path, reg)
                except Exception as exc:  # keep one broken pack from killing the app
                    print(f"[gameplayer] pack '{path.name}' failed to load: {exc}", file=sys.stderr)
    for module in extra_pack_modules:
        register = getattr(module, "register", None)
        if callable(register):
            register(reg)
    return reg
