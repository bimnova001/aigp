"""Game profiles: key bindings, skill packs, window matching, persistence."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import atomic_write_text

CHANNELS = ("move", "look", "attack", "use")

DEFAULT_BINDINGS: dict[str, str] = {
    "forward": "w",
    "back": "s",
    "left": "a",
    "right": "d",
    "jump": "space",
    "sprint": "ctrl",
    "attack": "mouse_left",
    "use": "mouse_right",
    "interact": "e",
}
BINDING_NAMES: tuple[str, ...] = tuple(DEFAULT_BINDINGS.keys())

BUILTIN_IDS = frozenset({"generic", "minecraft"})


@dataclass
class Profile:
    id: str
    name: str
    process_match: str = ""
    title_contains: str = ""
    packs: list[str] = field(default_factory=lambda: ["generic"])
    bindings: dict[str, str] = field(default_factory=dict)
    cursor_mode: str = "captured"
    system_prompt_extra: str = ""
    online_risk: bool = False
    allow_raw_keys: bool = True
    overrides: dict[str, Any] = field(default_factory=dict)

    def effective_bindings(self) -> dict[str, str]:
        """Resolve bindings over the defaults.

        An explicit empty string in ``bindings`` means "this action has no
        key" (unbound), which is how the GUI keyboard can clear a default
        binding without falling back to it.
        """
        out = dict(DEFAULT_BINDINGS)
        for raw_key, value in (self.bindings or {}).items():
            key = str(raw_key).strip() if isinstance(raw_key, str) else ""
            if not key:
                continue
            if key.lower() in DEFAULT_BINDINGS:
                key = key.lower()
            token = value.strip().lower() if isinstance(value, str) else ""
            if token:
                out[key] = token
            else:
                out.pop(key, None)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "process_match": self.process_match,
            "title_contains": self.title_contains,
            "packs": list(self.packs),
            "bindings": dict(self.bindings),
            "cursor_mode": self.cursor_mode,
            "system_prompt_extra": self.system_prompt_extra,
            "online_risk": self.online_risk,
            "allow_raw_keys": self.allow_raw_keys,
            "overrides": dict(self.overrides),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Profile":
        if not isinstance(data, dict) or not data.get("id"):
            raise ValueError("profile needs an id")
        packs = data.get("packs")
        bindings = data.get("bindings")
        overrides = data.get("overrides")
        cursor_mode = data.get("cursor_mode", "captured")
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            process_match=str(data.get("process_match") or ""),
            title_contains=str(data.get("title_contains") or ""),
            packs=[str(p) for p in packs] if isinstance(packs, list) else ["generic"],
            bindings=dict(bindings) if isinstance(bindings, dict) else {},
            cursor_mode=cursor_mode if cursor_mode in ("captured", "free") else "captured",
            system_prompt_extra=str(data.get("system_prompt_extra") or ""),
            online_risk=bool(data.get("online_risk", False)),
            allow_raw_keys=bool(data.get("allow_raw_keys", True)),
            overrides=dict(overrides) if isinstance(overrides, dict) else {},
        )


MC_PROMPT_EXTRA = (
    "Game: Minecraft (default controls). Left click = attack/mine, right click = use/place. "
    "E opens the inventory or closes it. Keys 1-9 select the hotbar slot. Ctrl is the sprint key "
    "(hold forward + ctrl). The camera turns with relative mouse motion (look) and the crosshair "
    "is always at the screen center, so aim by turning until the target block is under the crosshair. "
    "Mining a block requires holding attack for a while (stone ~1.5-3s with a pickaxe, wood ~2-3s by hand)."
)


def BUILTIN_PROFILES() -> list[Profile]:
    return [
        Profile(
            id="generic",
            name="ทั่วไป (Generic)",
            packs=["generic"],
        ),
        Profile(
            id="minecraft",
            name="Minecraft",
            process_match="javaw.exe",
            title_contains="Minecraft",
            packs=["generic", "minecraft"],
            system_prompt_extra=MC_PROMPT_EXTRA,
        ),
    ]


PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
PROFILE_EXPORT_FORMAT = "aigp-profile"
PROFILE_EXPORT_VERSION = 1


def is_valid_profile_id(profile_id: Any) -> bool:
    return isinstance(profile_id, str) and bool(PROFILE_ID_RE.match(profile_id))


def sanitize_profile_id(raw: Any) -> str:
    """Turn an arbitrary string into a safe, non-empty profile id."""
    text = str(raw or "").strip().lower()
    text = re.sub(r"[^a-z0-9_-]+", "-", text).strip("-_")
    return text[:48] or "profile"


def unique_profile_id(base: str, existing: set[str]) -> str:
    """Return ``base`` or ``base-2``, ``base-3``, ... not present in ``existing``."""
    root = sanitize_profile_id(base)
    taken = {str(x).lower() for x in existing} | {x.lower() for x in BUILTIN_IDS}
    candidate = root
    n = 2
    while candidate.lower() in taken:
        candidate = f"{root}-{n}"
        n += 1
    return candidate


def export_profile_document(profile: Profile) -> dict[str, Any]:
    """Envelope written by the GUI's Export button (also accepted bare)."""
    return {
        "format": PROFILE_EXPORT_FORMAT,
        "version": PROFILE_EXPORT_VERSION,
        "profile": profile.to_dict(),
    }


def parse_profile_export(data: Any) -> Profile:
    """Parse an exported profile document, or a plain profile JSON object."""
    if not isinstance(data, dict):
        raise ValueError("ไฟล์โปรไฟล์ต้องเป็น JSON object")
    payload: Any = data
    if "profile" in data and (
        str(data.get("format") or "") == PROFILE_EXPORT_FORMAT or isinstance(data.get("profile"), dict)
    ):
        version = data.get("version", PROFILE_EXPORT_VERSION)
        if isinstance(version, (int, float)) and version > PROFILE_EXPORT_VERSION:
            raise ValueError(f"ไฟล์โปรไฟล์เวอร์ชัน {version} ใหม่เกินกว่าโปรแกรมนี้จะอ่านได้")
        payload = data.get("profile")
    return Profile.from_dict(payload)


def export_profile_to_file(profile: Profile, path: Path) -> Path:
    target = Path(path)
    target.write_text(
        json.dumps(export_profile_document(profile), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return target


def load_profile_from_file(path: Path) -> Profile:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"อ่านไฟล์ไม่ได้: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"ไฟล์ไม่ใช่ JSON ที่ถูกต้อง: {exc}") from exc
    return parse_profile_export(data)


class ProfileStore:
    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self._profiles: dict[str, Profile] = {}
        self._loaded = False

    def _seed(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        for prof in BUILTIN_PROFILES():
            path = self.dir / f"{prof.id}.json"
            if not path.exists():
                atomic_write_text(path, json.dumps(prof.to_dict(), ensure_ascii=False, indent=2))

    def load_all(self) -> list[Profile]:
        self._seed()
        result: dict[str, Profile] = {}
        for path in sorted(self.dir.glob("*.json")):
            try:
                prof = Profile.from_dict(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
            result[prof.id] = prof
        # Builtins always exist even if their file was corrupted.
        for prof in BUILTIN_PROFILES():
            result.setdefault(prof.id, prof)
        self._profiles = result
        self._loaded = True
        ordered = [p for p in result.values() if p.id not in BUILTIN_IDS]
        builtin = [result[pid] for pid in ("generic", "minecraft") if pid in result]
        return builtin + ordered

    def get(self, profile_id: str) -> Profile | None:
        if not self._loaded:
            self.load_all()
        return self._profiles.get(profile_id)

    def save(self, profile: Profile) -> None:
        if not is_valid_profile_id(profile.id):
            raise ValueError(f"profile id ไม่ถูกต้อง: {profile.id!r}")
        self.dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            self.dir / f"{profile.id}.json",
            json.dumps(profile.to_dict(), ensure_ascii=False, indent=2),
        )
        self._profiles[profile.id] = profile

    def import_profile(self, profile: Profile) -> Profile:
        """Save ``profile`` under a fresh, safe id (never overwrites existing)."""
        existing = {p.id for p in self.load_all()}
        existing |= set(self._profiles)
        new_id = unique_profile_id(profile.id, existing)
        data = profile.to_dict()
        data["id"] = new_id
        imported = Profile.from_dict(data)
        self.save(imported)
        return imported

    def delete(self, profile_id: str) -> bool:
        if profile_id in BUILTIN_IDS:
            return False
        path = self.dir / f"{profile_id}.json"
        if not path.exists():
            return False
        path.unlink()
        self._profiles.pop(profile_id, None)
        return True

    def suggest_for_process(self, process: str, title: str) -> Profile | None:
        proc = (process or "").lower()
        ttl = (title or "").lower()
        best: Profile | None = None
        best_score = 0
        for prof in self.load_all():
            pm = prof.process_match.strip().lower()
            tc = prof.title_contains.strip().lower()
            if not pm and not tc:
                continue
            if pm and proc != pm:
                continue
            if tc and tc not in ttl:
                continue
            score = (2 if pm else 0) + (1 if tc else 0)
            if score > best_score:
                best, best_score = prof, score
        return best
